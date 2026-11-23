from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AISettings, CalendarLog, Garment, Outfit, UserProfile
from ..schemas import CanvasLayoutUpdateRequest, OutfitRefineRequest, StylistRequest
from ..services.ai_engine import (
    diagnose_wardrobe_gaps,
    generate_stylist_outfits,
    generate_tryon_visual,
    refine_outfit_conversational,
)
from ..services.weather import get_tomorrow_weather

router = APIRouter(prefix="/api/stylist", tags=["stylist"])


def _hydrate_outfit(outfit: Outfit, garment_map: Dict[int, Garment]) -> Dict[str, Any]:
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
        "chat_history": outfit.chat_history or [],
        "is_saved": outfit.is_saved,
        "created_at": outfit.created_at.isoformat() if outfit.created_at else None,
    }


@router.get("/outfits")
def list_outfits(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    all_garments = db.query(Garment).all()
    garment_map = {g.id: g for g in all_garments}
    outfits = db.query(Outfit).order_by(Outfit.id.desc()).limit(24).all()
    return [_hydrate_outfit(o, garment_map) for o in outfits]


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
    settings = db.query(AISettings).first() or AISettings()

    weather = await get_tomorrow_weather(
        lat=profile.city_lat,
        lon=profile.city_lon,
        city_display=profile.city_display or "上海",
    )
    if req.custom_temp_min is not None:
        weather["temp_min"] = req.custom_temp_min
    if req.custom_temp_max is not None:
        weather["temp_max"] = req.custom_temp_max
    if req.custom_weather_desc:
        weather["weather_desc"] = req.custom_weather_desc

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

    generated = await generate_stylist_outfits(
        garments=garments,
        profile=profile,
        weather=weather,
        occasion=req.occasion,
        mood=req.mood or "",
        must_include_ids=req.must_include_ids or [],
        wake_up_idle=bool(req.wake_up_idle),
        recent_worn_ids=list(set(recent_worn_ids)),
        settings=settings,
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
            chat_history=[],
            is_saved=True,
            is_demo=False,
        )
        db.add(new_outfit)
        db.commit()
        db.refresh(new_outfit)
        saved_outfits.append(_hydrate_outfit(new_outfit, garment_map))

    return {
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
    settings = db.query(AISettings).first() or AISettings()

    result = await refine_outfit_conversational(
        outfit=outfit,
        instruction=req.instruction,
        all_garments=all_garments,
        profile=profile,
        settings=settings,
    )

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
    return _hydrate_outfit(outfit, garment_map)


@router.put("/outfits/{outfit_id}/canvas")
def update_outfit_canvas(
    outfit_id: int,
    req: CanvasLayoutUpdateRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    outfit = db.query(Outfit).filter(Outfit.id == outfit_id).first()
    if not outfit:
        raise HTTPException(status_code=404, detail="未找到该穿搭方案")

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
