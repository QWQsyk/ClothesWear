from __future__ import annotations

import asyncio
import hashlib

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import BASE_DIR, get_db
from ..models import AISettings, Garment
from ..schemas import GarmentBase, GarmentResponse, GarmentUpdate
from ..seed_demo import ensure_default_records
from ..services.platform import effective_ai_settings
from ..services.image_access import ensure_viewable
from ..services.uploads import check_garment_count, check_storage, read_image_upload
from ..services.ai_engine import analyze_garment_with_ai
from ..services.image_proc import (
    extract_manual_garment,
    process_uploaded_garment_image,
    resolve_original_path,
    sam_available,
    sam_preview_png,
)

router = APIRouter(prefix="/api/wardrobe", tags=["wardrobe"])

# path -> (mtime, sha1) so re-hashing existing originals is cheap
_HASH_CACHE: Dict[str, Any] = {}


def _file_sha1(path) -> Optional[str]:
    try:
        st = path.stat()
    except OSError:
        return None
    key = str(path)
    cached = _HASH_CACHE.get(key)
    if cached and cached[0] == st.st_mtime:
        return cached[1]
    digest = hashlib.sha1(path.read_bytes()).hexdigest()
    _HASH_CACHE[key] = (st.st_mtime, digest)
    return digest


def _find_duplicate_upload(db: Session, new_original_rel: str) -> Optional[Dict[str, Any]]:
    """
    Uploads are normalised (EXIF-rotated, resized, re-encoded as PNG) the same
    way every time, so the same photo produces byte-identical originals.
    """
    new_hash = _file_sha1(BASE_DIR / "data" / new_original_rel.lstrip("/"))
    if not new_hash:
        return None
    matches = []
    for g in db.query(Garment).all():
        rel = g.original_image_path or ""
        if rel == new_original_rel or not rel.startswith("/images/"):
            continue
        if _file_sha1(BASE_DIR / "data" / rel.lstrip("/")) == new_hash:
            matches.append(g)
    if not matches:
        return None
    return {
        "garment_count": len(matches),
        "garments": [{"id": g.id, "name": g.name, "category": g.category} for g in matches[:8]],
        "message": f"这张照片之前上传过，衣橱里已有 {len(matches)} 件来自它的单品："
        + "、".join(g.name for g in matches[:4])
        + ("等" if len(matches) > 4 else "")
        + "。可以只勾选还没入库的部分。",
    }


@router.get("", response_model=List[GarmentResponse])
def list_garments(
    category: Optional[str] = Query(None),
    season: Optional[str] = Query(None),
    color_temp: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    favorite_only: bool = Query(False),
    db: Session = Depends(get_db),
):
    q = db.query(Garment)
    if category and category != "all":
        q = q.filter(Garment.category == category)
    if color_temp and color_temp != "all":
        q = q.filter(Garment.color_temp == color_temp)
    if favorite_only:
        q = q.filter(Garment.is_favorite == True)

    items = q.order_by(Garment.is_favorite.desc(), Garment.id.desc()).all()

    if season and season != "all":
        items = [g for g in items if season in (g.seasons or [])]
    if search and search.strip():
        kw = search.strip().lower()
        items = [
            g
            for g in items
            if kw in (g.name or "").lower()
            or kw in (g.sub_category or "").lower()
            or kw in (g.primary_color or "").lower()
            or kw in (g.material or "").lower()
            or any(kw in t.lower() for t in (g.style_tags or []))
        ]
    return items


@router.post("/analyze")
async def analyze_upload(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Step 1 of Upload:
    - Runs 18-class SegFormer B2 Clothes neural human-parsing & multi-garment segmentation
    - Automatically strips street background, face, hair, and bare skin
    - Splits full-body outfit photos into standalone transparent cutouts (Outerwear, Tops, Pants/Skirt, Dress, Shoes, Bag)
    - Extracts accurate foreground colors per garment mask
    - Optionally enriches via configured Vision LLM (Cloud OpenAI-compatible or Local Ollama)
    """
    file_bytes = await read_image_upload(file)
    check_storage(db)
    check_garment_count(db)

    # segmentation is seconds of CPU work: run it in a thread so other requests (and /api/health) keep flowing
    img_result = await run_in_threadpool(
        process_uploaded_garment_image, file_bytes, file.filename or "garment.png"
    )
    settings, _ = effective_ai_settings(db)

    segmented_items = img_result.get("segmented_items", [])

    # Check if live Vision LLM is configured; if so, enrich the segmented cutouts
    has_live_llm = (
        settings.active_provider == "local_ollama"
        or bool((settings.openai_api_key or "").strip())
    )

    if has_live_llm:
        async def tag(item: Dict[str, Any]) -> Dict[str, Any]:
            cut_rel = item.get("cutout_image_path", "").lstrip("/")
            cut_disk = BASE_DIR / "data" / cut_rel
            cut_bytes = cut_disk.read_bytes() if cut_disk.exists() else file_bytes
            return await analyze_garment_with_ai(
                image_bytes=cut_bytes,
                filename=file.filename or "garment.png",
                extracted_colors=item,
                settings=settings,
            )

        # One vision call per cutout, run concurrently (flat lays can have 5+ items)
        all_tags = await asyncio.gather(*(tag(it) for it in segmented_items))
        for item, ai_tags in zip(segmented_items, all_tags):
            _merge_ai_tags(item, ai_tags)
    else:
        for item in segmented_items:
            item["ai_source"] = item.get("ai_source") or "FASHN SegFormer-B4 + LaMa-ONNX"

    primary = segmented_items[0]
    duplicate_notice = await run_in_threadpool(_find_duplicate_upload, db, img_result["original_image_path"])
    return {
        "original_image_path": img_result["original_image_path"],
        "cutout_image_path": primary["cutout_image_path"],
        "is_multi_garment": len(segmented_items) > 1,
        "segmented_items": segmented_items,
        "duplicate_notice": duplicate_notice,
        **primary,
    }


class GarmentCreatePayload(GarmentBase):
    original_image_path: str
    cutout_image_path: str


def _merge_ai_tags(item: Dict[str, Any], ai_tags: Dict[str, Any]) -> None:
    """Apply vision-model tags (and a colour-review override, if any) to a segmented item."""
    if ai_tags.get("ai_source") == "local_smart_extractor":
        item["ai_source"] = item.get("ai_source") or "FASHN SegFormer-B4 + LaMa-ONNX"
        return
    for k in ("name", "category", "sub_category", "material", "fit_type", "seasons",
              "temp_min", "temp_max", "style_tags", "occasions", "ai_description", "target_gender"):
        if ai_tags.get(k):
            item[k] = ai_tags[k]
    item["ai_source"] = ai_tags.get("ai_source")
    if ai_tags.get("color_source") == "vision_review":
        for k in ("primary_color", "primary_color_hex", "color_temp"):
            item[k] = ai_tags[k]
        item["color_review_note"] = ai_tags.get("color_review_note", "")
        item["ai_description"] = f"{item.get('ai_description', '')}（颜色校正：{item['color_review_note']}）"


class SegmentPoint(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    label: int = 1


class SegmentRequest(BaseModel):
    original_image_path: str
    points: List[SegmentPoint]
    variant: int = 0


def _check_segment_request(req: SegmentRequest, db: Session) -> List[Dict[str, Any]]:
    ensure_viewable(db, req.original_image_path)
    if not sam_available():
        raise HTTPException(status_code=503, detail="点选分割模型未安装，请运行 python -m backend.download_models")
    pts = [p.model_dump() for p in req.points][:24]
    if not any(p["label"] for p in pts):
        raise HTTPException(status_code=400, detail="请至少在衣物上点一个「选中」点")
    try:
        resolve_original_path(req.original_image_path)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    return pts


@router.post("/segment/preview")
async def segment_preview(req: SegmentRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Live mask preview for point-click segmentation (MobileSAM)."""
    pts = _check_segment_request(req, db)
    return await run_in_threadpool(sam_preview_png, req.original_image_path, pts, req.variant)


@router.post("/segment/extract")
async def segment_extract(req: SegmentRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Turn a point-click selection into a new segmented item (cutout + colours + AI tags)."""
    pts = _check_segment_request(req, db)
    check_storage(db)
    try:
        item = await run_in_threadpool(extract_manual_garment, req.original_image_path, pts, req.variant)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    settings, _ = effective_ai_settings(db)
    if settings.active_provider == "local_ollama" or (settings.openai_api_key or "").strip():
        cut = BASE_DIR / "data" / item["cutout_image_path"].lstrip("/")
        ai_tags = await analyze_garment_with_ai(
            image_bytes=cut.read_bytes(), filename=cut.name, extracted_colors=item, settings=settings
        )
        _merge_ai_tags(item, ai_tags)
    return item


@router.post("", response_model=GarmentResponse)
def create_garment(
    payload: GarmentCreatePayload,
    db: Session = Depends(get_db),
):
    from ..services.styling_rules import infer_target_gender

    ensure_viewable(db, payload.original_image_path)
    ensure_viewable(db, payload.cutout_image_path)
    check_garment_count(db)
    tg = (payload.target_gender or "").strip().lower()
    if tg not in ("male", "female", "unisex"):
        tg = infer_target_gender(
            payload.name,
            payload.category,
            payload.sub_category or "",
            payload.ai_description or "",
            payload.style_tags or [],
        )
    garment = Garment(
        name=payload.name,
        category=payload.category,
        sub_category=payload.sub_category or "",
        original_image_path=payload.original_image_path,
        cutout_image_path=payload.cutout_image_path,
        prefer_original=bool(payload.prefer_original),
        primary_color=payload.primary_color or "",
        primary_color_hex=payload.primary_color_hex or "#D8D2C7",
        secondary_color=payload.secondary_color or "",
        secondary_color_hex=payload.secondary_color_hex or "",
        color_temp=payload.color_temp or "中性",
        material=payload.material or "",
        fit_type=payload.fit_type or "合身",
        seasons=payload.seasons or ["春", "秋"],
        temp_min=payload.temp_min if payload.temp_min is not None else 10,
        temp_max=payload.temp_max if payload.temp_max is not None else 25,
        style_tags=payload.style_tags or [],
        occasions=payload.occasions or ["日常通勤"],
        ai_description=payload.ai_description or "",
        is_favorite=bool(payload.is_favorite),
        is_demo=False,
        target_gender=tg,
    )
    db.add(garment)
    db.commit()
    db.refresh(garment)
    return garment


@router.put("/{garment_id}", response_model=GarmentResponse)
def update_garment(
    garment_id: int,
    payload: GarmentUpdate,
    db: Session = Depends(get_db),
):
    garment = db.query(Garment).filter(Garment.id == garment_id).first()
    if not garment:
        raise HTTPException(status_code=404, detail="未找到该衣物单品")

    update_data = payload.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        setattr(garment, k, v)

    db.commit()
    db.refresh(garment)
    return garment


@router.delete("/{garment_id}")
def delete_garment(garment_id: int, db: Session = Depends(get_db)):
    garment = db.query(Garment).filter(Garment.id == garment_id).first()
    if not garment:
        raise HTTPException(status_code=404, detail="未找到该衣物单品")
    db.delete(garment)
    db.commit()
    return {"ok": True, "deleted_id": garment_id}


@router.post("/demo/reset")
def reset_demo_wardrobe(db: Session = Depends(get_db)):
    res = ensure_default_records(db, force_reseed_demo=True)
    return {"ok": True, **res}


@router.delete("/demo/clear")
def clear_demo_wardrobe(db: Session = Depends(get_db)):
    deleted = db.query(Garment).filter(Garment.is_demo == True).delete()
    db.commit()
    return {"ok": True, "deleted_count": deleted}
