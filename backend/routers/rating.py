from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Garment
from ..services import rating_eval, rating_set
from ..services.preferences import DISLIKE_REASONS

router = APIRouter(prefix="/api/rating", tags=["rating"])


class RateIn(BaseModel):
    rating: Optional[int] = None  # 1 like / 0 so-so / -1 no / null clears
    reason: Optional[str] = None  # -1 only: too_cold | too_hot | colors | item | occasion
    garment_ids: Optional[List[int]] = None  # the disliked piece(s) when reason == "item"


def _hydrate(look: Dict[str, Any], gmap: Dict[int, Garment], ratings: Dict[str, Any]) -> Dict[str, Any]:
    gs = []
    for gid in look["garment_ids"]:
        g = gmap.get(gid)
        if g:
            gs.append({"id": g.id, "name": g.name, "category": g.category, "primary_color": g.primary_color,
                       "image_url": g.original_image_path if g.prefer_original
                       else (g.cutout_image_path or g.original_image_path)})
    return {"id": look["id"], "scenario": look["scenario"], "title": look.get("title", ""), "garments": gs,
            "rating": (ratings.get(look["id"]) or {}).get("rating"),
            "reason": (ratings.get(look["id"]) or {}).get("reason", ""),
            "reason_garment_ids": (ratings.get(look["id"]) or {}).get("reason_garment_ids", [])}


@router.get("")
def get_set(db: Session = Depends(get_db)) -> Dict[str, Any]:
    data = rating_set.load()
    gmap = {g.id: g for g in db.query(Garment).all()}
    looks = sorted(data["looks"].values(), key=lambda l: l.get("created_at", ""))
    return {"summary": rating_set.summary(data),
            "looks": [_hydrate(l, gmap, data["ratings"]) for l in looks]}


@router.post("/batch")
async def new_batch(n_scenarios: int = 10, db: Session = Depends(get_db)) -> Dict[str, Any]:
    # CPU-bound (~2 s per scenario): run off the event loop
    added = await asyncio.to_thread(rating_eval.generate_batch, db, max(1, min(20, n_scenarios)))
    return {"added": len(added)}


@router.post("/{look_id}")
def rate(look_id: str, body: RateIn) -> Dict[str, Any]:
    if body.rating not in (None, -1, 0, 1):
        raise HTTPException(status_code=400, detail="rating 只能是 1、0、-1 或 null")
    if body.reason and body.reason not in DISLIKE_REASONS:
        raise HTTPException(status_code=400, detail="未知的点踩原因")
    try:
        return {"summary": rating_set.rate(look_id, body.rating, body.reason or "", body.garment_ids)}
    except KeyError:
        raise HTTPException(status_code=404, detail="没有这套搭配")


@router.get("/eval")
async def evaluate(db: Session = Depends(get_db)) -> Dict[str, Any]:
    return await asyncio.to_thread(rating_eval.evaluate, db)
