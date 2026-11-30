"""The LLM may compose its own looks; the rule engine still vetoes unsafe ones."""
import asyncio
import functools
import json

import pytest

import backend.services.ai_engine as eng
from backend.models import AISettings
from tests.test_rule_engine import PROFILE, WARDROBE

WEATHER = {"temp_min": 13, "temp_max": 21}


def _pick_free():
    """A warm-enough look that differs from every seed-0 candidate in at least 2 items."""
    import itertools
    kw = dict(need_outerwear=True, max_looks=6, max_gap=22, seed=0)
    cands = [set(c["garment_ids"]) for c in eng._rule_based_aesthetic_looks(
        WARDROBE, PROFILE, WEATHER, "日常通勤", "", [], False, [], **kw)]
    t = eng._temp_targets(13, 21)
    zero = {g.id: 0 for g in WARDROBE}
    best = None
    for c in itertools.product([1, 2, 3], [4, 5, 6], [7, 8], [10, 11]):
        if all(len(set(c) - x) >= 2 for x in cands):
            sc, n = eng._score_combo([g for g in WARDROBE if g.id in c], zero, t, True, PROFILE, WEATHER)
            if n["temp_penalty"] == 0 and (best is None or sc > best[0]):
                best = (sc, list(c))
    return best[1]


FREE = _pick_free()


@pytest.fixture(autouse=True)
def fixed_candidates(monkeypatch):
    monkeypatch.setattr(eng, "_rule_based_aesthetic_looks",
                        functools.partial(eng._rule_based_aesthetic_looks, seed=0))


def run(monkeypatch, *replies):
    calls = []

    async def fake_llm(system, user, settings):
        calls.append(user)
        r = replies[min(len(calls), len(replies)) - 1]
        return json.dumps(r, ensure_ascii=False)

    monkeypatch.setattr(eng, "call_llm", fake_llm)
    out = asyncio.run(eng.generate_stylist_outfits(
        WARDROBE, PROFILE, WEATHER, "日常通勤", "", [], False, [], AISettings(), preferences=None))
    return out, calls


def test_free_look_is_kept_and_marked(monkeypatch):
    free = {"items": FREE, "theme": "白T牛仔配风衣", "title": "学院午后", "fit_score": 9}
    out, calls = run(monkeypatch, [{"candidate": "C1", "title": "稳妥通勤"}, free])
    assert len(calls) == 1 and "自由搭配" in calls[0]
    assert out[0]["source"] == "rules" and out[0]["title"] == "Look 01 · 稳妥通勤"
    assert out[1]["garment_ids"] == FREE and out[1]["source"] == "stylist" and out[1]["theme"] == "白T牛仔配风衣"
    assert out[1]["title"].startswith("Look 02")


def test_invalid_free_looks_are_rejected(monkeypatch):
    bad = [
        {"items": [1, 6, 11]},          # 白T + 短裙 without coat on a 13°C morning
        {"items": [3, 2, 4, 10]},       # two tops
        {"items": [3, 4, 999]},         # unknown id
        {"items": [4, 10]},             # no top
        {"items": [3, 5, 8, 11, 14]},   # only one item away from C1
    ]
    out, _ = run(monkeypatch, bad, {"items": [3, 5, 8, 11]})
    assert out and all(o["source"] == "rules" for o in out)


def test_restated_candidate_counts_as_that_pick(monkeypatch):
    out, _ = run(monkeypatch, [{"items": [14, 10, 8, 5, 3], "title": "模型写的标题"}], {})
    assert out[0]["title"] == "Look 01 · 模型写的标题" and out[0]["source"] == "rules"


def test_retry_asks_for_an_original_look(monkeypatch):
    out, calls = run(monkeypatch, [{"candidate": "C1"}, {"candidate": "C2"}],
                     {"items": [{"id": i, "name": "x"} for i in FREE], "theme": "白T牛仔配风衣", "title": "学院午后"})
    assert len(calls) == 2 and "已展示过的搭配" in calls[1]
    assert out[-1]["source"] == "stylist" and out[-1]["garment_ids"] == FREE
