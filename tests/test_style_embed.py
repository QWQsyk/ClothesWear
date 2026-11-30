"""FashionCLIP style signal: prompt mapping, scoring maths, graceful absence."""
import numpy as np

import backend.services.style_embed as se
from backend.services.ai_engine import _learned_item_bonus, _learned_pair_bonus


def test_style_prompts_map_chinese_options():
    p = se.style_prompts(["法式松弛感", "极简智性 (Clean Fit)", "不认识的风格"])
    assert len(p) == 2 and "French" in p[0] and "minimalist" in p[1]


def _signal():
    a, b, c = np.eye(3, dtype=np.float32)
    ab = se._norm(a + b)
    return {"item": {1: 0.7, 2: -0.6}, "vecs": {1: a, 2: ab, 3: c, 4: a},
            "cats": {1: "tops", 2: "bottoms", 3: "shoes", 4: "accessories"},
            "pair_mu": 0.3, "pair_sd": 0.2}


def test_pair_bonus_rewards_coherence_and_ignores_accessories():
    s = _signal()
    close = se.pair_bonus(s, [1, 2])      # cos 0.71 -> high
    far = se.pair_bonus(s, [1, 3])        # cos 0 -> low
    assert close > 0 > far
    assert se.pair_bonus(s, [1, 2, 4]) == close
    assert abs(close) <= se.PAIR_WEIGHT * se.CLIP_Z
    assert se.pair_bonus({}, [1, 2]) == 0.0 and se.pair_bonus(None, [1, 2]) == 0.0


def test_bonuses_flow_into_engine():
    prefs = {"style": _signal()}
    assert _learned_item_bonus(prefs, 1) == 0.7 and _learned_item_bonus({}, 1) == 0
    assert _learned_pair_bonus(prefs, [1, 2]) > 0 and _learned_pair_bonus({}, [1, 2]) == 0


def test_missing_model_is_a_no_op(monkeypatch, tmp_path):
    monkeypatch.setattr(se, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(se, "_session", None)
    assert not se.available()
    assert se.style_signal([], ["法式松弛感"]) == {}


def test_learned_bonuses_are_capped_together():
    prefs = {"item": {1: 4.0}, "style": {"item": {1: 3.0}}, "pair": {(1, 2): 4.0, (1, 3): 4.0, (2, 3): 4.0}}
    assert _learned_item_bonus(prefs, 1) == 3.0          # 10 + 3 stacked -> one cap
    assert _learned_pair_bonus(prefs, [1, 2, 3]) == 10.0  # 3 pairs x 4 x 1.5 = 18 -> capped


def test_category_offset_survives_centring(monkeypatch):
    rng = np.random.default_rng(1)
    vecs = {i: se._norm(rng.normal(size=8)) for i in range(1, 9)}
    cats = {1: "one_piece", 2: "one_piece", 3: "one_piece", 4: "tops", 5: "tops", 6: "tops", 7: "shoes", 8: "shoes"}
    fb = {1: -2.0, 2: -2.0, 4: 1.0}
    with_bias = se.taste_bonus(vecs, cats, fb)
    monkeypatch.setattr(se, "CATEGORY_MAX", 0.0)
    without = se.taste_bonus(vecs, cats, fb)
    # the unrated dress inherits the dislike of its category; tops (only one rated) get no offset
    assert with_bias[3] - without[3] == -1.0
    assert with_bias[5] == without[5]
