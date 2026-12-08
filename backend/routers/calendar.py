from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CalendarLog, Garment, Outfit, OutfitFeedback
from ..services.preferences import record_feedback
from ..services.wardrobe_insights import diagnose
from ..schemas import CalendarAssignRequest, CalendarManualLogRequest
from ..services.ai_engine import build_lookbook_canvas_layout
from .stylist import _hydrate_outfit

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


@router.get("")
def get_calendar_and_insights(db: Session = Depends(get_db)) -> Dict[str, Any]:
    all_garments = db.query(Garment).all()
    garment_map = {g.id: g for g in all_garments}
    all_outfits = db.query(Outfit).all()
    outfit_map = {o.id: o for o in all_outfits}

    logs = db.query(CalendarLog).order_by(CalendarLog.wear_date.desc()).all()
    hydrated_logs = []
    for log in logs:
        outfit = outfit_map.get(log.outfit_id)
        hydrated_logs.append(
            {
                "id": log.id,
                "wear_date": log.wear_date,
                "outfit_id": log.outfit_id,
                "occasion": log.occasion,
                "weather_summary": log.weather_summary,
                "note": log.note,
                "outfit": _hydrate_outfit(outfit, garment_map) if outfit else None,
            }
        )

    # Insights: most worn, idle garments, category counts
    sorted_by_wear = sorted((g for g in all_garments if (g.wear_count or 0) > 0), key=lambda g: g.wear_count, reverse=True)
    most_worn = [
        {
            "id": g.id,
            "name": g.name,
            "category": g.category,
            "wear_count": g.wear_count or 0,
            "last_worn_date": g.last_worn_date,
            "primary_color": g.primary_color,
            "primary_color_hex": g.primary_color_hex,
            "image_url": g.original_image_path
            if g.prefer_original
            else (g.cutout_image_path or g.original_image_path),
        }
        for g in sorted_by_wear[:5]
    ]

    idle_garments = [
        {
            "id": g.id,
            "name": g.name,
            "category": g.category,
            "wear_count": g.wear_count or 0,
            "primary_color": g.primary_color,
            "primary_color_hex": g.primary_color_hex,
            "image_url": g.original_image_path
            if g.prefer_original
            else (g.cutout_image_path or g.original_image_path),
        }
        for g in all_garments
        if (g.wear_count or 0) == 0
    ]

    cat_counts: Dict[str, int] = {}
    for g in all_garments:
        cat_counts[g.category] = cat_counts.get(g.category, 0) + 1

    return {
        "logs": hydrated_logs,
        "insights": {
            "total_garments": len(all_garments),
            "total_outfits": len(all_outfits),
            "scheduled_days": len(hydrated_logs),
            "idle_count": len(idle_garments),
            "most_worn": most_worn,
            "idle_garments": idle_garments,
            "category_counts": cat_counts,
            "diagnosis": diagnose(all_garments),
        },
    }


def _adjust_wear_counts(
    db: Session, removed_ids: List[int], added_ids: List[int], wear_date: str
) -> None:
    """
    Apply only the *difference* between the old and new outfit of a day, so
    re-saving or swapping a day's outfit never double-counts.
    """
    removed, added = set(removed_ids) - set(added_ids), set(added_ids) - set(removed_ids)
    touched = removed | added
    if not touched:
        return
    garments = {g.id: g for g in db.query(Garment).filter(Garment.id.in_(touched)).all()}
    for gid in removed:
        if gid in garments:
            garments[gid].wear_count = max(0, (garments[gid].wear_count or 0) - 1)
    for gid in added:
        if gid in garments:
            garments[gid].wear_count = (garments[gid].wear_count or 0) + 1
    db.flush()

    # last_worn_date = latest remaining calendar day containing the garment
    outfit_ids = {o.id: (o.garment_ids or []) for o in db.query(Outfit).all()}
    latest: Dict[int, str] = {}
    for log in db.query(CalendarLog).all():
        for gid in outfit_ids.get(log.outfit_id, []):
            if gid in touched and log.wear_date > latest.get(gid, ""):
                latest[gid] = log.wear_date
    for gid, g in garments.items():
        if gid in latest:
            g.last_worn_date = latest[gid]
        elif gid in removed and g.last_worn_date == wear_date:
            g.last_worn_date = None


def _assign_outfit(
    db: Session,
    outfit: Outfit,
    wear_date: str,
    occasion: Optional[str],
    weather_summary: Optional[str],
    note: Optional[str],
    keep_saved: bool = True,
) -> None:
    """Put `outfit` on `wear_date`, replacing whatever was there, and update
    wear counts, last-worn dates (which drive the cooldown) and taste learning."""
    old_ids: List[int] = []
    existing = db.query(CalendarLog).filter(CalendarLog.wear_date == wear_date).first()
    is_new_choice = not existing or existing.outfit_id != outfit.id
    if existing and existing.outfit_id != outfit.id:
        _withdraw_lock(db, existing.outfit_id)
    if existing:
        prev = db.query(Outfit).filter(Outfit.id == existing.outfit_id).first()
        old_ids = list(prev.garment_ids or []) if prev else []
        existing.outfit_id = outfit.id
        existing.occasion = occasion or outfit.occasion
        existing.weather_summary = weather_summary or ""
        existing.note = note or existing.note
    else:
        db.add(
            CalendarLog(
                wear_date=wear_date,
                outfit_id=outfit.id,
                occasion=occasion or outfit.occasion,
                weather_summary=weather_summary or "",
                note=note or "",
            )
        )
    db.flush()
    _adjust_wear_counts(db, old_ids, list(outfit.garment_ids or []), wear_date)
    if keep_saved:
        outfit.is_saved = True  # scheduled outfits are always kept
    if is_new_choice:
        record_feedback(db, "lock", outfit.garment_ids or [], outfit.id)


@router.post("")
def schedule_outfit_on_date(
    req: CalendarAssignRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    outfit = db.query(Outfit).filter(Outfit.id == req.outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")
    _assign_outfit(db, outfit, req.wear_date, req.occasion, req.weather_summary, req.note)
    db.commit()
    return {"ok": True, "wear_date": req.wear_date, "outfit_id": req.outfit_id}


@router.post("/manual")
def log_worn_garments(
    req: CalendarManualLogRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    "What I actually wore": the user picks garments from the wardrobe instead of
    a generated outfit. We wrap them in a lightweight outfit (source="manual") so
    the calendar, wear counts, cooldown and preference learning all work as usual.
    """
    try:
        date.fromisoformat(req.wear_date)
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式应为 YYYY-MM-DD")
    ids = list(dict.fromkeys(int(i) for i in req.garment_ids))
    if not ids:
        raise HTTPException(status_code=400, detail="请至少选择一件单品")
    found = {g.id: g for g in db.query(Garment).filter(Garment.id.in_(ids)).all()}
    if len(found) != len(ids):
        raise HTTPException(status_code=404, detail="部分单品不存在或已被删除")
    garments = [found[i] for i in ids]

    # Same day already holds an identical manual record → just update its details.
    existing = db.query(CalendarLog).filter(CalendarLog.wear_date == req.wear_date).first()
    prev = db.query(Outfit).filter(Outfit.id == existing.outfit_id).first() if existing else None
    if prev and prev.source == "manual" and sorted(prev.garment_ids or []) == sorted(ids):
        outfit = prev
    else:
        palette, seen = [], set()
        for g in garments:
            if g.primary_color_hex and g.primary_color_hex not in seen:
                seen.add(g.primary_color_hex)
                palette.append({"name": g.primary_color, "hex": g.primary_color_hex})
        outfit = Outfit(
            title="今日实穿",
            subtitle=" · ".join(g.name for g in garments)[:300],
            occasion=req.occasion or "日常通勤",
            garment_ids=ids,
            role_mapping={g.category: g.id for g in garments},
            canvas_layout=build_lookbook_canvas_layout(garments),
            color_palette=palette,
            source="manual",
            # not shown among saved looks; the calendar reference alone keeps it alive
            is_saved=False,
            is_demo=False,
        )
        db.add(outfit)
        db.flush()

    _assign_outfit(db, outfit, req.wear_date, req.occasion, req.weather_summary, req.note, keep_saved=False)
    db.commit()
    garment_map = {g.id: g for g in garments}
    return {"ok": True, "wear_date": req.wear_date, "outfit": _hydrate_outfit(outfit, garment_map)}


def _withdraw_lock(db: Session, outfit_id: int) -> None:
    row = (
        db.query(OutfitFeedback)
        .filter(OutfitFeedback.outfit_id == outfit_id, OutfitFeedback.signal == "lock")
        .order_by(OutfitFeedback.id.desc())
        .first()
    )
    if row:
        db.delete(row)


@router.delete("/{wear_date}")
def remove_calendar_log(wear_date: str, db: Session = Depends(get_db)):
    existing = db.query(CalendarLog).filter(CalendarLog.wear_date == wear_date).first()
    if not existing:
        raise HTTPException(status_code=404, detail="该日期暂无穿搭记录")
    outfit = db.query(Outfit).filter(Outfit.id == existing.outfit_id).first()
    _withdraw_lock(db, existing.outfit_id)
    db.delete(existing)
    db.flush()
    _adjust_wear_counts(db, list(outfit.garment_ids or []) if outfit else [], [], wear_date)
    db.commit()
    return {"ok": True}
