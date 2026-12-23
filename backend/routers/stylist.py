from __future__ import annotations
import asyncio

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AISettings, CalendarLog, Garment, Outfit, OutfitFeedback, UserProfile
from ..schemas import CanvasLayoutUpdateRequest, OutfitFeedbackRequest, OutfitRefineRequest, StylistRequest
from ..services import style_embed
from ..services.image_access import ensure_viewable
from ..services.ai_engine import (
    diagnose_wardrobe_gaps,
    generate_stylist_outfits,
    generate_tryon_visual,
    refine_outfit_conversational,
)
from ..services.preferences import DISLIKE_REASONS, clear_feedback, compute_preferences, outfit_feedback_state, record_feedback
from ..services.platform import effective_ai_settings
from ..services.weather import add_feels_like, get_weather_for_date

UNSAVED_TTL = timedelta(days=3)  # unsaved proposals are pruned after this
RECENT_WINDOW = timedelta(hours=12)  # unsaved proposals still shown after a reload

router = APIRouter(prefix="/api/stylist", tags=["stylist"])


def _taste_note(garment_ids: List[int], prefs: Optional[Dict[str, Any]], garment_map: Dict[int, Garment]) -> str:
    """One line telling the user which of their past signals this look builds on."""
    if not prefs:
        return ""
    item, pair = prefs.get("item") or {}, prefs.get("pair") or {}
    ids = [i for i in garment_ids if i in garment_map]
    liked = sorted((i for i in ids if item.get(i, 0) >= 1.0), key=lambda i: -item[i])
    combos = [(a, b) for (a, b), v in pair.items() if v >= 1.0 and a in ids and b in ids]
    bits = []
    if combos:
        a, b = combos[0]
        bits.append(f"「{garment_map[a].name}」+「{garment_map[b].name}」是你点赞或穿过的组合")
    elif liked:
        bits.append("用到了你常穿或点赞过的「" + "」「".join(garment_map[i].name for i in liked[:2]) + "」")
    return "根据你的反馈：" + "；".join(bits) if bits else ""


def _hydrate_outfit(
    outfit: Outfit, garment_map: Dict[int, Garment], feedback: Optional[str] = None,
    prefs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    g_list = []
    for gid in outfit.garment_ids or []:
        g = garment_map.get(gid)
        if g:
            g_list.append(
                {
                    "id": g.id,
                    "name": g.name,
                    "category": g.category,
                    "sub_category": g.sub_category,
                    "primary_color": g.primary_color,
                    "primary_color_hex": g.primary_color_hex,
                    "color_temp": g.color_temp,
                    "material": g.material,
                    "fit_type": g.fit_type,
                    "image_url": g.original_image_path
                    if g.prefer_original
                    else (g.cutout_image_path or g.original_image_path),
                }
            )
    return {
        "id": outfit.id,
        "title": outfit.title,
        "subtitle": outfit.subtitle,
        "occasion": outfit.occasion,
        "mood": outfit.mood,
        "weather_snapshot": outfit.weather_snapshot or {},
        "garment_ids": outfit.garment_ids or [],
        "garments": g_list,
        "role_mapping": outfit.role_mapping or {},
        "canvas_layout": outfit.canvas_layout or [],
        "tryon_image_path": outfit.tryon_image_path or "",
        "color_palette": outfit.color_palette or [],
        "styling_reason": outfit.styling_reason or "",
        "proportion_analysis": outfit.proportion_analysis or "",
        "styling_tips": outfit.styling_tips or "",
        "aesthetic_score": outfit.aesthetic_score or 94,
        "source": outfit.source or "rules",
        "theme": outfit.theme or "",
        "chat_history": outfit.chat_history or [],
        "is_saved": outfit.is_saved,
        "user_feedback": feedback,
        "taste_note": _taste_note(outfit.garment_ids or [], prefs, garment_map) if not feedback else "",
        "created_at": outfit.created_at.isoformat() if outfit.created_at else None,
    }


@router.get("/outfits")
def list_outfits(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    all_garments = db.query(Garment).all()
    garment_map = {g.id: g for g in all_garments}
    since = datetime.utcnow() - RECENT_WINDOW
    outfits = (
        db.query(Outfit)
        .filter((Outfit.is_saved == True) | (Outfit.created_at >= since))  # noqa: E712
        .filter((Outfit.source != "manual") | (Outfit.is_saved == True))  # noqa: E712  hand-logged days live in the calendar
        .order_by(Outfit.id.desc())
        .limit(24)
        .all()
    )
    prefs = compute_preferences(db)
    return [_hydrate_outfit(o, garment_map, outfit_feedback_state(db, o.id), prefs) for o in outfits]


def _protected_outfit_ids(db: Session) -> set:
    """Outfits referenced by the calendar must never be deleted."""
    return {log.outfit_id for log in db.query(CalendarLog).all()}


def _prune_unsaved(db: Session, extra_ids: List[int]) -> None:
    protected = _protected_outfit_ids(db)
    cutoff = datetime.utcnow() - UNSAVED_TTL
    q = db.query(Outfit).filter(Outfit.is_saved == False)  # noqa: E712
    for o in q.all():
        if o.id in protected:
            continue
        if o.id in extra_ids or (o.created_at and o.created_at < cutoff):
            db.query(OutfitFeedback).filter(
                OutfitFeedback.outfit_id == o.id, OutfitFeedback.signal.in_(["like", "dislike"])
            ).update({"outfit_id": None}, synchronize_session=False)  # keep the taste signal
            db.delete(o)


class DiscardRequest(BaseModel):
    ids: List[int]


@router.post("/outfits/discard")
def discard_outfits(req: DiscardRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Drop proposals the user chose not to keep; saved / scheduled outfits are never touched."""
    _prune_unsaved(db, list(req.ids))
    db.commit()
    return {"ok": True}


async def _with_style(garments: List[Garment], profile: UserProfile, prefs: Dict[str, Any]) -> Dict[str, Any]:
    """Attach the FashionCLIP style signal (no-op when the model isn't installed)."""
    prefs["style"] = await asyncio.to_thread(
        style_embed.style_signal, garments, profile.preferred_styles or [], prefs.get("item") or {})
    return prefs


def _with_recent_items(db: Session, prefs: Dict[str, Any]) -> Dict[str, Any]:
    """How often each garment appeared in proposals from the last 3 days (to rotate the wardrobe)."""
    since = datetime.utcnow() - timedelta(days=3)
    counts: Dict[int, int] = {}
    for o in db.query(Outfit).filter(Outfit.created_at >= since).all():
        for gid in o.garment_ids or []:
            counts[gid] = counts.get(gid, 0) + 1
    prefs = dict(prefs)
    prefs["recent_items"] = counts
    return prefs


@router.post("/generate")
async def generate_outfits_endpoint(
    req: StylistRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    garments = db.query(Garment).all()
    if len(garments) < 2:
        raise HTTPException(
            status_code=400,
            detail="衣橱中至少需要 2 件以上衣物才能生成搭配，请先上传衣物或载入示例衣橱。",
        )

    profile = db.query(UserProfile).first() or UserProfile()
    # fast mode never calls the LLM, so it doesn't count against the daily quota
    settings, _ = effective_ai_settings(db, charge_kind=None if (req.mode or "full") == "fast" else "ai")

    weather = await get_weather_for_date(
        lat=profile.city_lat,
        lon=profile.city_lon,
        city_display=profile.city_display or "上海",
        target_date=req.target_date,
    )
    if req.custom_temp_min is not None:
        weather["temp_min"] = req.custom_temp_min
    if req.custom_temp_max is not None:
        weather["temp_max"] = req.custom_temp_max
    if req.custom_weather_desc:
        weather["weather_desc"] = req.custom_weather_desc
    add_feels_like(weather, profile.thermal_bias)

    # Find garments worn in the last `cooldown_days`
    cooldown_days = settings.cooldown_days or 3
    cutoff_date = (datetime.now() - timedelta(days=cooldown_days)).strftime("%Y-%m-%d")
    recent_logs = db.query(CalendarLog).filter(CalendarLog.wear_date >= cutoff_date).all()
    recent_outfit_ids = [log.outfit_id for log in recent_logs]
    recent_worn_ids: List[int] = []
    if recent_outfit_ids:
        recent_outfits = db.query(Outfit).filter(Outfit.id.in_(recent_outfit_ids)).all()
        for ro in recent_outfits:
            recent_worn_ids.extend(ro.garment_ids or [])

    # "fast" skips the LLM (an AISettings copy without a key makes call_llm a no-op),
    # so the rule engine's looks show instantly; the UI then asks for "full".
    run_settings = settings
    if (req.mode or "full") == "fast":
        run_settings = AISettings(active_provider="cloud_openai", openai_api_key="")

    generated = await generate_stylist_outfits(
        garments=garments,
        profile=profile,
        weather=weather,
        occasion=req.occasion,
        mood=req.mood or "",
        must_include_ids=req.must_include_ids or [],
        wake_up_idle=bool(req.wake_up_idle),
        recent_worn_ids=list(set(recent_worn_ids)),
        settings=run_settings,
        preferences=(prefs := await _with_style(garments, profile, _with_recent_items(db, compute_preferences(db)))),
    )

    garment_map = {g.id: g for g in garments}
    saved_outfits = []
    for item in generated:
        new_outfit = Outfit(
            title=item["title"],
            subtitle=item["subtitle"],
            occasion=item["occasion"],
            mood=item["mood"],
            weather_snapshot=weather,
            garment_ids=item["garment_ids"],
            role_mapping=item["role_mapping"],
            canvas_layout=item["canvas_layout"],
            color_palette=item["color_palette"],
            styling_reason=item["styling_reason"],
            proportion_analysis=item["proportion_analysis"],
            styling_tips=item["styling_tips"],
            aesthetic_score=item["aesthetic_score"],
            source=item.get("source") or "rules",
            theme=item.get("theme") or "",
            chat_history=[],
            is_saved=False,  # only favourited / scheduled outfits are kept
            is_demo=False,
        )
        db.add(new_outfit)
        db.commit()
        db.refresh(new_outfit)
        saved_outfits.append(_hydrate_outfit(new_outfit, garment_map, None, prefs))

    _prune_unsaved(db, list(req.replace_ids or []))
    db.commit()

    return {
        "mode": req.mode or "full",
        "weather": weather,
        "outfits": saved_outfits,
        "wardrobe_notes": diagnose_wardrobe_gaps(garments, weather),
    }


@router.post("/outfits/{outfit_id}/refine")
async def refine_outfit_endpoint(
    outfit_id: int,
    req: OutfitRefineRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    outfit = db.query(Outfit).filter(Outfit.id == outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")

    all_garments = db.query(Garment).all()
    garment_map = {g.id: g for g in all_garments}
    profile = db.query(UserProfile).first() or UserProfile()
    settings, _ = effective_ai_settings(db)

    result = await refine_outfit_conversational(
        outfit=outfit,
        instruction=req.instruction,
        all_garments=all_garments,
        profile=profile,
        settings=settings,
    )

    before, after = set(outfit.garment_ids or []), set(result["garment_ids"] or [])
    record_feedback(db, "swap_out", before - after, outfit.id)
    record_feedback(db, "swap_in", after - before, outfit.id)
    tryon_cleared = before != after and bool(outfit.tryon_image_path)
    if tryon_cleared:
        # the old picture shows clothes that are no longer in the look
        outfit.tryon_image_path = ""
    outfit.garment_ids = result["garment_ids"]
    outfit.canvas_layout = result["canvas_layout"]
    outfit.color_palette = result["color_palette"]
    outfit.styling_reason = result["styling_reason"]
    outfit.styling_tips = result["styling_tips"]

    history = list(outfit.chat_history or [])
    history.append({"role": "user", "content": req.instruction})
    history.append({"role": "assistant", "content": result["reply"]})
    outfit.chat_history = history

    db.commit()
    db.refresh(outfit)
    data = _hydrate_outfit(outfit, garment_map, outfit_feedback_state(db, outfit.id))
    data["tryon_cleared"] = tryon_cleared
    return data


@router.post("/outfits/{outfit_id}/feedback")
def outfit_feedback(
    outfit_id: int,
    req: OutfitFeedbackRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """👍 saves the outfit and teaches the engine; 👎 teaches it what to avoid."""
    outfit = db.query(Outfit).filter(Outfit.id == outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")
    if req.signal not in ("like", "dislike", "clear"):
        raise HTTPException(status_code=400, detail="signal 只能是 like / dislike / clear")
    reason = req.reason or ""
    if req.signal == "dislike" and reason and reason not in DISLIKE_REASONS:
        raise HTTPException(status_code=400, detail="未知的点踩原因")
    detail: Dict[str, Any] = {}
    if req.signal == "dislike" and reason == "item":
        picked = [g for g in (req.garment_ids or []) if g in (outfit.garment_ids or [])]
        if not picked:
            raise HTTPException(status_code=400, detail="请选出不喜欢的那一件")
        detail["garment_ids"] = picked
    if req.signal == "dislike" and reason == "occasion":
        detail["occasion"] = outfit.occasion or ""
    clear_feedback(db, outfit.id, ["like", "dislike"])
    if req.signal in ("like", "dislike"):
        record_feedback(db, req.signal, outfit.garment_ids or [], outfit.id,
                        reason=reason if req.signal == "dislike" else "", detail=detail)
    in_calendar = outfit.id in _protected_outfit_ids(db)
    outfit.is_saved = req.signal == "like" or in_calendar
    db.commit()
    db.refresh(outfit)
    garment_map = {g.id: g for g in db.query(Garment).all()}
    data = _hydrate_outfit(outfit, garment_map, outfit_feedback_state(db, outfit.id))
    data["user_feedback_reason"] = reason if req.signal == "dislike" else ""
    return data


@router.get("/preferences")
def get_learned_preferences(db: Session = Depends(get_db)) -> Dict[str, Any]:
    prefs = compute_preferences(db)
    return {
        "n_signals": prefs["n_signals"],
        "liked": prefs["liked_names"],
        "disliked": prefs["disliked_names"],
    }


@router.put("/outfits/{outfit_id}/canvas")
def update_outfit_canvas(
    outfit_id: int,
    req: CanvasLayoutUpdateRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    outfit = db.query(Outfit).filter(Outfit.id == outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")

    for item in req.canvas_layout:
        # the poster renderer pastes these files in: without this check a layout could name someone else's photo
        ensure_viewable(db, item.get("image_url") or None)
    outfit.canvas_layout = req.canvas_layout
    db.commit()
    db.refresh(outfit)
    all_garments = db.query(Garment).all()
    return _hydrate_outfit(outfit, {g.id: g for g in all_garments})


@router.post("/outfits/{outfit_id}/tryon")
async def create_outfit_tryon(
    outfit_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    outfit = db.query(Outfit).filter(Outfit.id == outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")

    all_garments = db.query(Garment).all()
    garment_map = {g.id: g for g in all_garments}
    selected = [garment_map[gid] for gid in (outfit.garment_ids or []) if gid in garment_map]
    profile = db.query(UserProfile).first() or UserProfile()
    settings = db.query(AISettings).first() or AISettings()

    res = await generate_tryon_visual(
        outfit=outfit,
        garments=selected,
        profile=profile,
        settings=settings,
    )
    outfit.tryon_image_path = res["tryon_image_path"]
    db.commit()
    db.refresh(outfit)
    return {
        "outfit": _hydrate_outfit(outfit, garment_map),
        "message": res["message"],
    }


@router.delete("/outfits/{outfit_id}")
def delete_outfit(outfit_id: int, db: Session = Depends(get_db)):
    outfit = db.query(Outfit).filter(Outfit.id == outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")
    db.delete(outfit)
    db.commit()
    return {"ok": True}
