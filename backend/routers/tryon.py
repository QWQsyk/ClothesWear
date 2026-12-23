from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..models import AISettings, Garment, Outfit, TryOnSettings, UserProfile
from ..services import tryon as vto
from ..services.key_vault import remember_key
from ..services.ai_engine import generate_tryon_visual
from ..services.platform import charge, effective_tryon_settings
from ..services.uploads import check_storage
from ..auth import check_base_url, current_user_id, get_current_user
from .settings import _mask_key, _resolve_key
from .stylist import _hydrate_outfit

router = APIRouter(prefix="/api/tryon", tags=["tryon"])


class TryOnSettingsIn(BaseModel):
    provider: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    model: Optional[str] = None


class ModelRequest(BaseModel):
    source: str  # "photo" | "virtual"
    photo_id: Optional[str] = None


def _get_cfg(db: Session) -> TryOnSettings:
    cfg = db.query(TryOnSettings).first()
    if not cfg:
        cfg = TryOnSettings()
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def _public(cfg: TryOnSettings, db: Optional[Session] = None) -> Dict[str, Any]:
    eff, platform = effective_tryon_settings(db, cfg) if db is not None else (cfg, False)
    return {
        "uses_platform": platform,  # no own key: the site's key is used, with a daily limit
        "provider": cfg.provider,
        "base_url": cfg.base_url,
        "api_key": _mask_key(cfg.api_key),
        "model": cfg.model,
        "model_image_path": cfg.model_image_path or "",
        "model_source": cfg.model_source or "",
        "ready": vto.tryon_ready(eff),
        "price_per_image": vto.price_per_image(eff.model or ""),
    }


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"settings": _public(_get_cfg(db), db), "presets": vto.PRESETS}


@router.put("/settings")
def update_settings(payload: TryOnSettingsIn, request: Request, db: Session = Depends(get_db)) -> Dict[str, Any]:
    cfg = _get_cfg(db)
    data = payload.model_dump(exclude_unset=True)
    check_base_url(get_current_user(request), data.get("base_url"))
    if "api_key" in data:
        data["api_key"] = _resolve_key(data["api_key"], cfg.api_key or "").strip()
    if data.get("provider") and data["provider"] not in {p["id"] for p in vto.PRESETS}:
        raise HTTPException(status_code=400, detail="不支持的图像服务")
    for k, v in data.items():
        if v is not None:
            setattr(cfg, k, v.strip() if isinstance(v, str) else v)
    cfg.updated_at = datetime.utcnow()
    remember_key(db, cfg.api_key, cfg.base_url)
    db.commit()
    db.refresh(cfg)
    return {"settings": _public(cfg)}


@router.post("/model")
async def set_model(req: ModelRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    check_storage(db)
    cfg = _get_cfg(db)
    profile = db.query(UserProfile).first() or UserProfile()
    if req.source == "photo":
        photos = profile.body_photos or []
        photo = next((p for p in photos if p.get("id") == req.photo_id), photos[0] if photos else None)
        if not photo:
            raise HTTPException(status_code=400, detail="还没有上传全身照")
        try:
            cfg.model_image_path = await run_in_threadpool(vto.model_from_photo, photo.get("url", ""))
        except vto.TryOnError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        cfg.model_source = "photo"
        db.commit()
        return {"settings": _public(cfg, db)}

    if req.source != "virtual":
        raise HTTPException(status_code=400, detail="source 只能是 photo 或 virtual")
    eff, platform = effective_tryon_settings(db, cfg)
    if not (eff.api_key or "").strip():
        raise HTTPException(status_code=400, detail="生成虚拟模特需要先填写图像模型 API Key")
    if platform:
        charge(db, "tryon")

    snapshot = TryOnSettings(provider=eff.provider, base_url=eff.base_url, api_key=eff.api_key, model=eff.model)

    async def work() -> Dict[str, Any]:
        path = await vto.generate_virtual_model(snapshot, profile)
        s = SessionLocal()
        try:
            c = _get_cfg(s)
            c.model_image_path, c.model_source = path, "virtual"
            s.commit()
            return {"settings": _public(c)}
        finally:
            s.close()

    return {"job_id": vto.start_job("model", work())}


@router.delete("/model")
def clear_model(db: Session = Depends(get_db)) -> Dict[str, Any]:
    cfg = _get_cfg(db)
    cfg.model_image_path, cfg.model_source = "", ""
    db.commit()
    return {"settings": _public(cfg, db)}


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> Dict[str, Any]:
    job = vto.job_status(job_id, owner=current_user_id())
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")
    return job


@router.post("/outfits/{outfit_id}")
async def tryon_outfit(outfit_id: int, force: bool = False, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Real try-on in the background when configured; otherwise the local collage poster right away."""
    check_storage(db)
    outfit = db.query(Outfit).filter(Outfit.id == outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")
    garment_map = {g.id: g for g in db.query(Garment).all()}
    selected = [garment_map[i] for i in (outfit.garment_ids or []) if i in garment_map]
    cfg, platform = effective_tryon_settings(db, _get_cfg(db))

    if not vto.tryon_ready(cfg):
        profile = db.query(UserProfile).first() or UserProfile()
        res = await generate_tryon_visual(outfit=outfit, garments=selected, profile=profile,
                                          settings=db.query(AISettings).first() or AISettings())
        outfit.tryon_image_path = res["tryon_image_path"]
        db.commit()
        db.refresh(outfit)
        return {"mode": "composite", "outfit": _hydrate_outfit(outfit, garment_map),
                "message": "还没有配置试穿模型，先生成了拼贴画报。在「我的档案」里设置后即可真人试穿。"}

    if platform:
        charge(db, "tryon")
    return {"mode": "tryon", "job_id": _start_tryon_job(outfit, selected, cfg, force)}


def _start_tryon_job(outfit: Outfit, selected, cfg: TryOnSettings, force: bool) -> str:
    snapshot = TryOnSettings(provider=cfg.provider, base_url=cfg.base_url, api_key=cfg.api_key,
                             model=cfg.model, model_image_path=cfg.model_image_path)
    outfit_id, wanted = outfit.id, sorted(g.id for g in selected)

    async def work() -> Dict[str, Any]:
        res = await vto.generate_tryon(snapshot, selected, use_cache=not force)
        s = SessionLocal()
        try:
            o = s.query(Outfit).filter(Outfit.id == outfit_id).first()
            gm = {g.id: g for g in s.query(Garment).all()}
            if not o:
                return {**res, "outfit": None}
            if sorted(o.garment_ids or []) != wanted:
                # items were swapped while this ran: don't attach a picture of the old look
                return {**res, "outfit": _hydrate_outfit(o, gm), "stale": True}
            o.tryon_image_path = res["tryon_image_path"]
            s.commit()
            s.refresh(o)
            return {**res, "outfit": _hydrate_outfit(o, gm)}
        finally:
            s.close()

    return vto.start_job("tryon", work())


class BatchRequest(BaseModel):
    outfit_ids: List[int]


@router.post("/batch")
async def tryon_batch(req: BatchRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Try on several looks at once; looks whose current picture is already a real try-on are skipped."""
    check_storage(db)
    cfg, platform = effective_tryon_settings(db, _get_cfg(db))
    if not vto.tryon_ready(cfg):
        raise HTTPException(status_code=400, detail="请先在「审美档案与 AI 设置」里填写图像模型 Key 并设置试穿模特")
    garment_map = {g.id: g for g in db.query(Garment).all()}
    jobs: Dict[str, str] = {}
    skipped: List[int] = []
    for oid in req.outfit_ids[:6]:
        o = db.query(Outfit).filter(Outfit.id == oid).first()
        if not o:
            continue
        selected = [garment_map[i] for i in (o.garment_ids or []) if i in garment_map]
        if not selected:
            continue
        if "/tryons/vto_" in (o.tryon_image_path or ""):
            skipped.append(oid)
            continue
        if platform:
            try:
                charge(db, "tryon")
            except HTTPException as exc:
                if not jobs:
                    raise
                return {"jobs": jobs, "skipped": skipped, "quota_message": exc.detail}
        jobs[str(oid)] = _start_tryon_job(o, selected, cfg, force=False)
    return {"jobs": jobs, "skipped": skipped}
