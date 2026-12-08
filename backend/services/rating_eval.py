"""
Generate rating batches and score configurations against the user's ratings.

Configurations compared (each adds to the previous one):
    rules   - colour / temperature / proportion rules + ID-level feedback (ratings excluded)
    style   - + FashionCLIP preferred-style match and look coherence
    taste   - + FashionCLIP taste vector learned from the *other* rated looks
              (5-fold cross-validation, so a look never grades its own training data);
              every "no" counts as a whole-look dislike, as before dislike reasons existed
    reasons - same as taste, but a "no" with a reason only teaches what the reason is about
              (warmth calibration / colour pairs / the one piece / that occasion)
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ..models import Garment, UserProfile
from . import ai_engine as eng
from . import rating_set, style_embed
from .preferences import compute_preferences


def _need_outer(lo: float, hi: float) -> bool:
    return (lo + hi) / 2 < 22 or (hi - lo >= 7 and lo < 20)


def generate_batch(db: Session, n_scenarios: int = 10) -> List[Dict[str, Any]]:
    garments = db.query(Garment).all()
    profile = db.query(UserProfile).first() or UserProfile()
    # Exploratory on purpose: no learned taste, so batches don't just echo earlier ratings
    # (that made the second batch repeat one outfit and the evaluation leak).
    prefs = compute_preferences(db, include_ratings=False)
    prefs["item"], prefs["pair"], prefs["accent_pref"] = {}, {}, 0.0
    prefs["occasion_item"], prefs["temp_offset"] = {}, 0.0
    prefs["style"] = style_embed.style_signal(garments, profile.preferred_styles or [])
    seed = random.randrange(1 << 30)
    looks: List[Dict[str, Any]] = []
    seen = set()
    # items shown earlier in the batch are rotated out, like the app does across days,
    # so the batch covers the wardrobe instead of rating the same favourite 20 times
    prefs["recent_items"] = dict(prefs.get("recent_items") or {})
    for k, sc in enumerate(rating_set.scenarios(n_scenarios, seed)):
        weather = {"temp_min": sc["temp_min"], "temp_max": sc["temp_max"]}
        res = eng._rule_based_aesthetic_looks(
            garments, profile, weather, sc["occasion"], "", [], False, [],
            need_outerwear=_need_outer(sc["temp_min"], sc["temp_max"]), preferences=prefs,
            seed=seed + k, max_looks=4, max_gap=25)
        for look in res:
            key = frozenset(look["garment_ids"])
            if key in seen:
                continue
            seen.add(key)
            looks.append({"scenario": sc, "garment_ids": look["garment_ids"], "title": look["title"],
                          "rule_score": look["rule_score"]})
            for gid in look["garment_ids"]:
                prefs["recent_items"][gid] = prefs["recent_items"].get(gid, 0) + 1
            if sum(1 for l in looks if l["scenario"] is sc) >= 3:
                break
    rating_set.drop_unrated()
    return rating_set.add_looks(looks)


def _score(look: Dict[str, Any], garments: List[Garment], gmap: Dict[int, Garment], profile: UserProfile,
           prefs: Dict[str, Any]) -> float:
    sc = look["scenario"]
    weather = {"temp_min": sc["temp_min"], "temp_max": sc["temp_max"]}
    lo, hi = eng._felt_temps(sc["temp_min"], sc["temp_max"], prefs)
    targets = eng._temp_targets(lo, hi)
    combo = [gmap[i] for i in look["garment_ids"] if i in gmap]
    item_scores = {g.id: eng._item_pref_score(g, profile, sc["occasion"], "", [], False, [])
                   + eng._learned_item_bonus(prefs, g.id, sc["occasion"]) for g in combo}
    s, _ = eng._score_combo(combo, item_scores, targets, _need_outer(lo, hi),
                            profile, weather, sc["occasion"])
    return s + eng._learned_pair_bonus(prefs, [g.id for g in combo])


def evaluate(db: Session, folds: int = 5) -> Dict[str, Any]:
    looks = [l for l in rating_set.rated() if l["garment_ids"]]
    out: Dict[str, Any] = {"n": len(looks), "configs": {}}
    if len(looks) < 6 or len({l["rating"] for l in looks}) < 2:
        out["message"] = "至少需要 6 条评分，并且包含不同的评价，才能评估"
        return out
    garments = db.query(Garment).all()
    gmap = {g.id: g for g in garments}
    profile = db.query(UserProfile).first() or UserProfile()
    ratings = [l["rating"] for l in looks]

    base = compute_preferences(db, include_ratings=False)
    rules = [_score(l, garments, gmap, profile, base) for l in looks]

    style_prefs = dict(base)
    style_prefs["style"] = style_embed.style_signal(garments, profile.preferred_styles or [], base.get("item") or {})
    style = [_score(l, garments, gmap, profile, style_prefs) for l in looks]

    order = list(range(len(looks)))
    random.Random(7).shuffle(order)
    taste: List[Optional[float]] = [None] * len(looks)
    reasons: List[Optional[float]] = [None] * len(looks)
    for f in range(folds):
        test = set(order[f::folds])
        train = [looks[i] for i in range(len(looks)) if i not in test]
        for use_reasons, dest in ((False, taste), (True, reasons)):
            p = compute_preferences(db, include_ratings=True, rated_looks=train, use_reasons=use_reasons)
            p["style"] = style_embed.style_signal(garments, profile.preferred_styles or [], p.get("item") or {})
            for i in test:
                dest[i] = _score(looks[i], garments, gmap, profile, p)

    for name, scores in (("rules", rules), ("style", style), ("taste", taste), ("reasons", reasons)):
        out["configs"][name] = round(rating_set.pairwise_accuracy(scores, ratings) or 0.0, 3)
    out["n_reasons"] = sum(1 for l in looks if l["rating"] == -1 and l.get("reason"))
    out["per_look"] = [{"id": l["id"], "rating": l["rating"], "reason": l.get("reason", ""),
                        "rules": round(a, 1), "style": round(b, 1), "taste": round(c, 1), "reasons": round(d, 1)}
                       for l, a, b, c, d in zip(looks, rules, style, taste, reasons)]
    return out
