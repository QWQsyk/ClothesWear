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

A dislike can carry a reason, which decides what it teaches instead of
blaming every garment and every pair in the look:
    too_cold / too_hot  -> personal warmth calibration only (temp_offset, °C)
    colors              -> pair scores only (these pieces clash together)
    item                -> item score of the chosen piece(s) only
    occasion            -> item scores for that occasion only
"""
from __future__ import annotations

import itertools
import math
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..models import Garment, Outfit, OutfitFeedback

SIGNAL_WEIGHTS = {"lock": 2.0, "like": 1.5, "dislike": -2.0, "swap_in": 1.0, "swap_out": -1.0,
                  "rated_like": 0.75, "rated_dislike": -1.0}  # benchmark ratings count half
PAIR_SIGNALS = {"lock", "like", "dislike", "rated_like", "rated_dislike"}
HALF_LIFE_DAYS = 30.0
DISLIKE_REASONS = {"too_cold", "too_hot", "colors", "item", "occasion"}
TEMP_STEP = 1.0   # °C per "too cold" / "too hot", before decay
TEMP_CAP = 4.0    # calibration never moves the felt temperature by more than this


def record_feedback(
    db: Session, signal: str, garment_ids: Iterable[int], outfit_id: Optional[int] = None,
    reason: str = "", detail: Optional[Dict[str, Any]] = None,
) -> None:
    ids = [int(g) for g in garment_ids]
    if signal not in SIGNAL_WEIGHTS or not ids:
        return
    if reason not in DISLIKE_REASONS:
        reason = ""
    db.add(OutfitFeedback(outfit_id=outfit_id, signal=signal, garment_ids=ids, reason=reason, detail=detail or {}))


def _apply_event(signal: str, w: float, ids: List[int], reason: str, detail: Dict[str, Any],
                 item: Dict[int, float], pair: Dict[Tuple[int, int], float],
                 occ_item: Dict[Tuple[str, int], float], temp: List[float]) -> None:
    """Route one decayed signal to the scores its reason is about."""
    if w < 0 and reason in ("too_cold", "too_hot"):
        # the clothes were fine, the warmth wasn't: shift how warm this person feels
        temp[0] += (TEMP_STEP if reason == "too_cold" else -TEMP_STEP) * (w / SIGNAL_WEIGHTS["dislike"])
        return
    if w < 0 and reason == "colors":
        for a, b in itertools.combinations(ids, 2):
            pair[(a, b)] = pair.get((a, b), 0.0) + w
        return
    if w < 0 and reason == "item":
        chosen = [int(g) for g in (detail.get("garment_ids") or []) if int(g) in ids] or ids
        for gid in chosen:
            item[gid] = item.get(gid, 0.0) + w
        return
    if w < 0 and reason == "occasion" and detail.get("occasion"):
        for gid in ids:
            key = (detail["occasion"], gid)
            occ_item[key] = occ_item.get(key, 0.0) + w
        return
    for gid in ids:
        item[gid] = item.get(gid, 0.0) + w
    if signal in PAIR_SIGNALS:
        for a, b in itertools.combinations(ids, 2):
            pair[(a, b)] = pair.get((a, b), 0.0) + w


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


def compute_preferences(db: Session, now: Optional[datetime] = None, include_ratings: bool = True,
                        rated_looks: Optional[List[Dict[str, Any]]] = None,
                        use_reasons: bool = True) -> Dict[str, Any]:
    """include_ratings adds the hand-rated benchmark looks as like/dislike signals;
    rated_looks overrides which of them (the evaluation uses this for cross-validation);
    use_reasons=False treats every dislike as a plain whole-look dislike (for comparison)."""
    from . import rating_set

    now = now or datetime.utcnow()
    item: Dict[int, float] = {}
    pair: Dict[Tuple[int, int], float] = {}
    occ_item: Dict[Tuple[str, int], float] = {}
    temp = [0.0]
    events = [(fb.signal, fb.created_at, fb.garment_ids, fb.reason or "", fb.detail or {})
              for fb in db.query(OutfitFeedback).all()]
    if include_ratings:
        # Ratings judge generated looks, not clothes actually worn: count each distinct
        # outfit once and at half weight, so a batch of near-identical looks can't swamp the rest.
        seen = set()
        for look in (rated_looks if rated_looks is not None else rating_set.rated()):
            sig = {1: "rated_like", -1: "rated_dislike"}.get(look["rating"])
            key = frozenset(look["garment_ids"])
            if sig and key not in seen:
                seen.add(key)
                detail = {"garment_ids": look.get("reason_garment_ids") or [],
                          "occasion": (look.get("scenario") or {}).get("occasion", "")}
                events.append((sig, datetime.fromisoformat(look.get("created_at") or now.isoformat()),
                               look["garment_ids"], look.get("reason") or "", detail))
    if not use_reasons:
        events = [(s, c, g, "", {}) for s, c, g, _r, _d in events]
    for signal, created_at, garment_ids, reason, detail in events:
        age = max(0.0, (now - (created_at or now)).total_seconds() / 86400.0)
        w = SIGNAL_WEIGHTS.get(signal, 0.0) * math.pow(0.5, age / HALF_LIFE_DAYS)
        _apply_event(signal, w, sorted(set(garment_ids or [])), reason, detail, item, pair, occ_item, temp)
    # keep scores in a sane range so feedback nudges rather than dictates
    item = {k: max(-4.0, min(4.0, v)) for k, v in item.items() if abs(v) > 0.05}
    pair = {k: max(-4.0, min(4.0, v)) for k, v in pair.items() if abs(v) > 0.05}
    occ_item = {k: max(-4.0, min(4.0, v)) for k, v in occ_item.items() if abs(v) > 0.05}
    temp_offset = max(-TEMP_CAP, min(TEMP_CAP, temp[0]))

    # Colour appetite: liked looks with a coloured piece vs liked all-neutral looks.
    # > 0 likes a colour accent, < 0 prefers neutral palettes; 0 with no evidence.
    garments_by_id = {g.id: g for g in db.query(Garment).all()}
    acc_r, neu_r = [], []
    for signal, created_at, garment_ids, reason, _detail in events:
        w = SIGNAL_WEIGHTS.get(signal, 0.0)
        if signal not in PAIR_SIGNALS or not w or reason not in ("", "colors"):
            continue  # a too-cold or one-bad-piece dislike says nothing about colour appetite
        gs = [garments_by_id[i] for i in garment_ids or [] if i in garments_by_id]
        if not gs:
            continue
        from .ai_engine import _accent_count
        (acc_r if _accent_count(gs) else neu_r).append(1.0 if w > 0 else -1.0)
    accent_pref = 0.0
    if len(acc_r) >= 3 and len(neu_r) >= 3:
        accent_pref = max(-1.0, min(1.0, (sum(acc_r) / len(acc_r)) - (sum(neu_r) / len(neu_r))))

    names = {g.id: g.name for g in db.query(Garment).filter(Garment.id.in_(list(item) or [-1])).all()}
    ranked = sorted(item.items(), key=lambda kv: -kv[1])
    return {
        "item": item,
        "pair": pair,
        "occasion_item": occ_item,
        # > 0: feels colder than the forecast (wants warmer clothes); °C
        "temp_offset": round(temp_offset, 2),
        "liked_names": [names[g] for g, v in ranked if v > 0.5 and g in names][:6],
        "disliked_names": [names[g] for g, v in reversed(ranked) if v < -0.5 and g in names][:6],
        "n_signals": db.query(OutfitFeedback).count(),
        "accent_pref": round(accent_pref, 2),
    }


def pair_score(pair_pref: Dict[Tuple[int, int], float], ids: List[int]) -> float:
    if not pair_pref:
        return 0.0
    return sum(pair_pref.get(p, 0.0) for p in itertools.combinations(sorted(set(ids)), 2))
