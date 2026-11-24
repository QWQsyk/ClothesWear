"""Offline outfit engine: weather fit, must-include, cooldown, diversity."""
from backend.models import Garment, UserProfile
from backend.services.ai_engine import _rule_based_aesthetic_looks, diagnose_wardrobe_gaps


def G(i, name, cat, color, hx, temp, mat, fit, lo, hi):
    return Garment(
        id=i, name=name, category=cat, sub_category="", primary_color=color, primary_color_hex=hx,
        color_temp=temp, material=mat, fit_type=fit, temp_min=lo, temp_max=hi,
        style_tags=[], occasions=["日常通勤"], wear_count=1, is_favorite=False,
    )


WARDROBE = [
    G(1, "白T", "tops", "云朵纯白", "#F2F4F8", "中性", "纯棉", "合身", 20, 32),
    G(2, "驼色毛衣", "tops", "驼色", "#B28E68", "暖调", "羊毛", "合身", 5, 18),
    G(3, "藏青衬衫", "tops", "藏青深蓝", "#24304E", "冷调", "纯棉", "宽松", 15, 26),
    G(4, "牛仔裤", "bottoms", "复古丹宁蓝", "#526A8E", "冷调", "丹宁", "修身", 5, 25),
    G(5, "卡其西裤", "bottoms", "经典卡其", "#C5B095", "暖调", "垂坠西装料", "高腰", 8, 26),
    G(6, "黑短裙", "bottoms", "曜石黑", "#1C1C1E", "中性", "羊毛", "短款", 12, 28),
    G(7, "驼色大衣", "outerwear", "驼色", "#B28E68", "暖调", "羊毛呢", "宽松", 0, 12),
    G(8, "风衣", "outerwear", "经典卡其", "#C5B095", "暖调", "棉", "宽松", 10, 20),
    G(10, "乐福鞋", "shoes", "曜石黑", "#1C1C1E", "中性", "皮", "合身", 5, 28),
    G(11, "白板鞋", "shoes", "云朵纯白", "#F2F4F8", "中性", "皮", "合身", 5, 30),
    G(14, "黑包", "accessories", "曜石黑", "#1C1C1E", "中性", "皮", "合身", 0, 35),
]
PROFILE = UserProfile(height_cm=168, body_shape="H型", skin_tone="暖调", preferred_styles=[])
CATS = {g.id: g.category for g in WARDROBE}


def looks(t_min, t_max, **kw):
    need_outer = (t_min + t_max) / 2 < 22 or t_max - t_min >= 7
    args = dict(must_include_ids=[], wake_up_idle=False, recent_worn_ids=[])
    args.update(kw)
    return _rule_based_aesthetic_looks(
        WARDROBE, PROFILE, {"temp_min": t_min, "temp_max": t_max}, "日常通勤", "",
        need_outerwear=need_outer, **args,
    )


def test_every_look_is_a_complete_outfit():
    for t in [(3, 10), (13, 21), (24, 31)]:
        for look in looks(*t):
            cats = {CATS[i] for i in look["garment_ids"]}
            assert cats & {"tops", "one_piece"}
            assert cats & {"bottoms", "one_piece"}
            assert "shoes" in cats


def test_cold_day_always_wears_a_coat():
    for look in looks(3, 10):
        assert any(CATS[i] == "outerwear" for i in look["garment_ids"])
        assert 1 not in look["garment_ids"], "白T (20~32°C) must not be picked at 3°C"


def test_hot_day_has_no_coat_and_no_wool_sweater():
    for look in looks(24, 31):
        assert not any(CATS[i] == "outerwear" for i in look["garment_ids"])
        assert 2 not in look["garment_ids"]


def test_must_include_is_respected():
    for look in looks(13, 21, must_include_ids=[5]):
        assert 5 in look["garment_ids"]


def test_recently_worn_item_is_avoided_when_alternatives_exist():
    top_ids = [i for look in looks(13, 21, recent_worn_ids=[1]) for i in look["garment_ids"] if CATS[i] == "tops"]
    assert top_ids and 1 not in top_ids[:1]


def test_looks_are_distinct():
    sets = [frozenset(i for i in look["garment_ids"] if CATS[i] != "accessories") for look in looks(13, 21)]
    assert len(sets) == len(set(sets))


def test_gap_notes_flag_missing_coat():
    no_coat = [g for g in WARDROBE if g.category != "outerwear"]
    notes = diagnose_wardrobe_gaps(no_coat, {"temp_min": 3, "temp_max": 10})
    assert any("外套" in n for n in notes)
