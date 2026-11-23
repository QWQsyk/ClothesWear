from __future__ import annotations

from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CalendarLog, Garment, Outfit
from ..schemas import CalendarAssignRequest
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
    sorted_by_wear = sorted(all_garments, key=lambda g: g.wear_count or 0, reverse=True)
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
        },
    }


@router.post("")
def schedule_outfit_on_date(
    req: CalendarAssignRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    outfit = db.query(Outfit).filter(Outfit.id == req.outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")

    existing = db.query(CalendarLog).filter(CalendarLog.wear_date == req.wear_date).first()
    if existing:
        existing.outfit_id = req.outfit_id
        existing.occasion = req.occasion or outfit.occasion
        existing.weather_summary = req.weather_summary or ""
        existing.note = req.note or existing.note
    else:
        log = CalendarLog(
            wear_date=req.wear_date,
            outfit_id=req.outfit_id,
            occasion=req.occasion or outfit.occasion,
            weather_summary=req.weather_summary or "",
            note=req.note or "",
        )
        db.add(log)

    # Increment wear_count and update last_worn_date for each garment in this outfit
    for gid in outfit.garment_ids or []:
        g = db.query(Garment).filter(Garment.id == gid).first()
        if g:
            g.wear_count = (g.wear_count or 0) + 1
            g.last_worn_date = req.wear_date

    db.commit()
    return {"ok": True, "wear_date": req.wear_date, "outfit_id": req.outfit_id}


@router.delete("/{wear_date}")
def remove_calendar_log(wear_date: str, db: Session = Depends(get_db)):
    existing = db.query(CalendarLog).filter(CalendarLog.wear_date == wear_date).first()
    if not existing:
        raise HTTPException(status_code=404, detail="该日期暂无穿搭记录")
    db.delete(existing)
    db.commit()
    return {"ok": True}
