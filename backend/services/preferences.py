"""
Learn the user's taste from feedback signals.

Signals (weights per garment):
    lock      +2.0   outfit was scheduled / actually worn
    like      +1.5   thumbs up / favourite
    dislike   -2.0   thumbs down
    swap_in   +1.0   garment the user asked to switch to in chat refinement
    swap_out  -1.0   garment the user asked to switch away from

Scores decay with a 30-day half-life so taste can drift. Besides per-garment
affinity we also learn pair affinity (which garments look good *together*),
because "likes this coat" and "likes this coat with these trousers" differ.
"""
from __future__ import annotations

import itertools
import math
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..models import Garment, Outfit, OutfitFeedback

SIGNAL_WEIGHTS = {"lock": 2.0, "like": 1.5, "dislike": -2.0, "swap_in": 1.0, "swap_out": -1.0}
PAIR_SIGNALS = {"lock", "like", "dislike"}
HALF_LIFE_DAYS = 30.0


def record_feedback(
    db: Session, signal: str, garment_ids: Iterable[int], outfit_id: Optional[int] = None
) -> None:
    ids = [int(g) for g in garment_ids]
    if signal not in SIGNAL_WEIGHTS or not ids:
        return
    db.add(OutfitFeedback(outfit_id=outfit_id, signal=signal, garment_ids=ids))


def clear_feedback(db: Session, outfit_id: int, signals: Iterable[str]) -> None:
    db.query(OutfitFeedback).filter(
        OutfitFeedback.outfit_id == outfit_id, OutfitFeedback.signal.in_(list(signals))
    ).delete(synchronize_session=False)


def outfit_feedback_state(db: Session, outfit_id: int) -> Optional[str]:
    row = (
        db.query(OutfitFeedback)
        .filter(OutfitFeedback.outfit_id == outfit_id, OutfitFeedback.signal.in_(["like", "dislike"]))
        .order_by(OutfitFeedback.id.desc())
        .first()
    )
    return row.signal if row else None


def compute_preferences(db: Session, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.utcnow()
    item: Dict[int, float] = {}
    pair: Dict[Tuple[int, int], float] = {}
    for fb in db.query(OutfitFeedback).all():
        age = max(0.0, (now - (fb.created_at or now)).total_seconds() / 86400.0)
        w = SIGNAL_WEIGHTS.get(fb.signal, 0.0) * math.pow(0.5, age / HALF_LIFE_DAYS)
        ids = sorted(set(fb.garment_ids or []))
        for gid in ids:
            item[gid] = item.get(gid, 0.0) + w
        if fb.signal in PAIR_SIGNALS:
            for a, b in itertools.combinations(ids, 2):
                pair[(a, b)] = pair.get((a, b), 0.0) + w
    # keep scores in a sane range so feedback nudges rather than dictates
    item = {k: max(-4.0, min(4.0, v)) for k, v in item.items() if abs(v) > 0.05}
    pair = {k: max(-4.0, min(4.0, v)) for k, v in pair.items() if abs(v) > 0.05}

    names = {g.id: g.name for g in db.query(Garment).filter(Garment.id.in_(list(item) or [-1])).all()}
    ranked = sorted(item.items(), key=lambda kv: -kv[1])
    return {
        "item": item,
        "pair": pair,
        "liked_names": [names[g] for g, v in ranked if v > 0.5 and g in names][:6],
        "disliked_names": [names[g] for g, v in reversed(ranked) if v < -0.5 and g in names][:6],
        "n_signals": db.query(OutfitFeedback).count(),
    }


def pair_score(pair_pref: Dict[Tuple[int, int], float], ids: List[int]) -> float:
    if not pair_pref:
        return 0.0
    return sum(pair_pref.get(p, 0.0) for p in itertools.combinations(sorted(set(ids)), 2))
