"""
A small hand-rated benchmark of rule-engine looks.

The user rates ~30 looks across varied occasions and temperatures as
like (+1) / so-so (0) / no (-1). The ratings are used two ways:

* as feedback for the taste model (like / dislike signals), and
* as an evaluation set: how well does a scoring configuration rank the looks
  the user liked above the ones they rejected (pairwise accuracy).

Stored as JSON under data/eval so no schema change is needed.
"""
from __future__ import annotations

import json
import random
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parents[2]
STORE = BASE_DIR / "data" / "eval" / "ratings.json"

OCCASIONS = ["日常通勤", "重要会议", "约会看展", "周末休闲", "户外旅行", "聚餐派对"]  # same list as the app
# early batches used names the app doesn't have, which silently skipped the formality rules
_OLD_OCCASIONS = {"约会": "约会看展", "正式会议": "重要会议", "朋友聚会": "聚餐派对", "户外出游": "户外旅行"}
TEMPS = [(0, 8), (6, 14), (12, 20), (17, 25), (22, 29), (26, 33)]
WINDS = [5, 15, 30]  # km/h daily max: calm / breezy / windy — so ratings can test the wind-chill model
RATING_SIGNAL = {1: 1.5, 0: 0.0, -1: -2.0}  # same weights as like / dislike feedback

_lock = threading.Lock()


def load() -> Dict[str, Any]:
    if STORE.exists():
        try:
            data = json.loads(STORE.read_text("utf-8"))
            for look in data.get("looks", {}).values():
                sc = look.get("scenario") or {}
                sc["occasion"] = _OLD_OCCASIONS.get(sc.get("occasion"), sc.get("occasion"))
            return data
        except Exception:
            pass
    return {"looks": {}, "ratings": {}}


def save(data: Dict[str, Any]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(STORE)


def scenarios(n: int, seed: Optional[int] = None) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    combos = [(o, t) for o in OCCASIONS for t in TEMPS]
    rng.shuffle(combos)
    return [{"occasion": o, "temp_min": lo, "temp_max": hi, "wind_kmh": rng.choice(WINDS)}
            for o, (lo, hi) in combos[:n]]


def add_looks(looks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    with _lock:
        data = load()
        out = []
        for look in looks:
            lid = uuid.uuid4().hex[:10]
            rec = {**look, "id": lid, "created_at": datetime.utcnow().isoformat()}
            data["looks"][lid] = rec
            out.append(rec)
        save(data)
    return out


def drop_unrated() -> None:
    """A new batch replaces looks that were never rated; rated ones are kept."""
    with _lock:
        data = load()
        data["looks"] = {k: v for k, v in data["looks"].items() if k in data["ratings"]}
        save(data)


def rate(look_id: str, rating: Optional[int], reason: str = "",
         reason_garment_ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """reason / reason_garment_ids: why a -1 look was rejected (see preferences.DISLIKE_REASONS)."""
    with _lock:
        data = load()
        if look_id not in data["looks"]:
            raise KeyError(look_id)
        if rating is None:
            data["ratings"].pop(look_id, None)
        else:
            rec: Dict[str, Any] = {"rating": int(rating), "at": datetime.utcnow().isoformat()}
            if int(rating) == -1 and reason:
                rec["reason"] = reason
                if reason == "item":
                    ids = set(data["looks"][look_id]["garment_ids"])
                    rec["reason_garment_ids"] = [int(g) for g in reason_garment_ids or [] if int(g) in ids]
            data["ratings"][look_id] = rec
        save(data)
    return summary(data)


def rated(data: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    data = data or load()
    return [{**data["looks"][k], "rating": v["rating"], "reason": v.get("reason", ""),
             "reason_garment_ids": v.get("reason_garment_ids", [])}
            for k, v in data["ratings"].items() if k in data["looks"]]


def summary(data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = data or load()
    r = [v["rating"] for v in data["ratings"].values()]
    return {"total": len(data["looks"]), "rated": len(r), "like": r.count(1), "so_so": r.count(0), "no": r.count(-1),
            "no_with_reason": sum(1 for v in data["ratings"].values() if v["rating"] == -1 and v.get("reason")),
            "unrated": [k for k in data["looks"] if k not in data["ratings"]]}


def item_feedback(looks: Optional[List[Dict[str, Any]]] = None) -> Dict[int, float]:
    """Per-garment signal from rated looks (accessories included), for the taste model."""
    out: Dict[int, float] = {}
    for look in looks if looks is not None else rated():
        w = RATING_SIGNAL.get(look["rating"], 0.0)
        for gid in set(look["garment_ids"]):
            out[gid] = out.get(gid, 0.0) + w
    return out


def pairwise_accuracy(scores: List[float], ratings: List[int]) -> Optional[float]:
    """Share of (better-rated, worse-rated) look pairs that the scores order correctly; ties count half."""
    good = total = 0.0
    for i in range(len(scores)):
        for j in range(len(scores)):
            if ratings[i] > ratings[j]:
                total += 1
                if scores[i] > scores[j]:
                    good += 1
                elif scores[i] == scores[j]:
                    good += 0.5
    return None if total == 0 else good / total
