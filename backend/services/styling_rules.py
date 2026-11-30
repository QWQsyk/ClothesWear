"""
Professional styling rules, expressed as scoring functions.

Each rule looks at a candidate outfit and returns (delta, note). `note` is a
short Chinese sentence explaining a hit or a violation; it is shown to the LLM
reviewer and can surface in the styling reasons. The rules encode widely
taught stylist principles (proportion, 60-30-10 colour, one focal point,
the third piece, formality matching, texture contrast, body-shape strategy),
not any individual designer's work.
"""
from __future__ import annotations

import colorsys
from typing import Any, Dict, List, Optional, Tuple

RuleResult = Tuple[float, Optional[str]]

# Rough visual area each category occupies in a full-length look
_AREA = {"outerwear": 0.40, "tops": 0.30, "one_piece": 0.55, "bottoms": 0.30, "shoes": 0.08, "accessories": 0.05}

_PATTERN_WORDS = ("条纹", "格", "印花", "字母", "图案", "碎花", "波点", "豹纹", "迷彩", "提花", "刺绣", "亮片")

# formality 1 (sporty) .. 5 (formal), matched on name / sub_category / material
_FORMALITY_WORDS = [
    (5, ("西装", "西服", "礼服", "衬衫裙", "高跟", "牛津鞋", "德比", "大衣", "羊绒")),
    (4, ("衬衫", "西裤", "乐福", "风衣", "针织开衫", "半身裙", "连衣裙", "毛呢", "皮鞋", "手提包")),
    (3, ("针织", "毛衣", "直筒", "牛仔", "夹克", "马甲", "棒球", "切尔西", "单肩", "腋下")),
    (2, ("T恤", "T 恤", "卫衣", "连帽", "休闲裤", "工装", "帆布", "德训", "板鞋", "双肩")),
    (1, ("运动", "瑜伽", "跑鞋", "拖鞋", "羽绒", "冲锋", "束脚", "加绒")),
]
_OCCASION_FORMALITY = {"重要会议": (4, 5), "日常通勤": (3, 4), "约会看展": (3, 4), "聚餐派对": (3, 5), "周末休闲": (1, 3), "户外旅行": (1, 3)}


def _text(g) -> str:
    return f"{g.name or ''}{g.sub_category or ''}{g.material or ''}"


def formality(g) -> int:
    t = _text(g)
    for level, words in _FORMALITY_WORDS:
        if any(w in t for w in words):
            return level
    return 3


def _hsv(hex_val: str) -> Tuple[float, float, float]:
    try:
        h = (hex_val or "#808080").lstrip("#")
        r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
        return colorsys.rgb_to_hsv(r, g, b)
    except ValueError:
        return 0.0, 0.0, 0.5


def is_statement(g) -> bool:
    """A piece that draws the eye: saturated colour or a visible pattern."""
    _, s, v = _hsv(g.primary_color_hex)
    return (s > 0.45 and v > 0.25) or any(w in _text(g) for w in _PATTERN_WORDS)


# ---------------------------------------------------------------- rules ---

def rule_proportion(combo, by_cat, ctx) -> RuleResult:
    top = by_cat.get("tops")
    bottom = by_cat.get("bottoms")
    if not (top and bottom):
        return 0.0, None
    tf, bf = top.fit_type or "", bottom.fit_type or ""
    if "短款" in tf or "高腰" in bf:
        return 3.0, "比例：短上衣/高腰下装把腰线提高，上下接近 1:2 的黄金分割"
    if "宽松" in tf and "宽松" not in bf and "高腰" not in bf and "短款" not in tf:
        return 0.5, "比例：上宽下窄，建议把上衣前摆塞进腰头露出腰线"
    return 0.0, None


def rule_color_60_30_10(combo, by_cat, ctx) -> RuleResult:
    from .ai_engine import _color_family

    share: Dict[str, float] = {}
    for g in combo:
        fam = _color_family(g.primary_color)
        share[fam] = share.get(fam, 0.0) + _AREA.get(g.category, 0.1)
    total = sum(share.values()) or 1.0
    parts = sorted((v / total for v in share.values()), reverse=True)
    main = parts[0]
    if len(parts) >= 2 and 0.45 <= main <= 0.8 and parts[-1] <= 0.2:
        return 3.0, "配色：主色约六成、辅色约三成、点缀色一成，符合 60-30-10 配色比例"
    if main > 0.9:
        return 1.0, "配色：全身同一色系，建议靠深浅或材质制造层次"
    if len(parts) >= 3 and main < 0.4:
        return -3.0, "配色：几种颜色面积相近，没有主色，显得零碎"
    return 0.0, None


def rule_one_focal_point(combo, by_cat, ctx) -> RuleResult:
    stars = [g for g in combo if is_statement(g)]
    if len(stars) == 1:
        return 3.0, f"焦点：全身只有「{stars[0].name}」一个视觉焦点，其他单品为它服务"
    if len(stars) >= 3:
        return -4.0, "焦点：亮色/图案单品太多，互相抢戏"
    if len(stars) == 2:
        return -1.0, "焦点：有两个视觉焦点，建议弱化其中一个"
    return 0.0, "焦点：全身都是基础款，可以用一件亮色配饰或图案单品点睛"


def rule_third_piece(combo, by_cat, ctx) -> RuleResult:
    if "outerwear" in by_cat or "accessories" in by_cat:
        return 2.0, "层次：有外套或配饰作为「第三件单品」，造型更完整"
    return -1.0, "层次：只有上下装，缺少第三件单品（外套、马甲、围巾或包）"


def rule_formality(combo, by_cat, ctx) -> RuleResult:
    levels = [formality(g) for g in combo if g.category != "accessories"]
    if not levels:
        return 0.0, None
    score, notes = 0.0, []
    spread = max(levels) - min(levels)
    if spread >= 3:
        score -= 3.0
        notes.append("正式度：单品之间正式程度落差太大，缺少过渡")
    elif spread == 2:
        notes.append("正式度：正装配休闲单品的刻意混搭，注意整体协调")
    lo, hi = _OCCASION_FORMALITY.get(ctx.get("occasion", ""), (1, 5))
    avg = sum(levels) / len(levels)
    if avg < lo - 0.5:
        score -= 3.0 + 3.0 * (lo - 0.5 - avg)  # the further below the occasion, the worse
        notes.append(f"正式度：整体偏休闲，不太适合{ctx.get('occasion')}")
    elif avg > hi + 0.5:
        score -= 2.0
        notes.append(f"正式度：整体偏正式，{ctx.get('occasion')}可以更放松")
    elif spread <= 1:
        score += 2.0
        notes.append(f"正式度：单品正式程度一致，契合{ctx.get('occasion') or '场合'}")
    return score, "；".join(notes) or None


def rule_texture(combo, by_cat, ctx) -> RuleResult:
    from .ai_engine import _texture

    tex = {t for t in (_texture(g) for g in combo if g.category != "accessories") if t}
    if len(tex) >= 2:
        return 2.0, "质感：软糯、挺括或垂坠的面料互相对比，层次丰富"
    return 0.0, None


def rule_body_shape(combo, by_cat, ctx) -> RuleResult:
    shape = ctx.get("body_shape", "") or ""
    top = by_cat.get("tops") or by_cat.get("outerwear")
    bottom = by_cat.get("bottoms")
    if not (top and bottom):
        return 0.0, None
    tv, bv = _hsv(top.primary_color_hex)[2], _hsv(bottom.primary_color_hex)[2]
    tf, bf = top.fit_type or "", bottom.fit_type or ""
    bt = _text(bottom)
    if "梨" in shape:
        if tv > bv + 0.1 and ("阔腿" in bt or "直筒" in bt or "A" in bt):
            return 3.0, "身形：浅色上装吸引视线向上，深色直筒/阔腿下装修饰胯部"
        if "修身" in bf or "紧身" in bt:
            return -2.0, "身形：梨形身材慎用紧身下装"
    if "苹果" in shape:
        if "修身" in tf:
            return -2.0, "身形：苹果型慎穿紧身上衣，可选垂坠或 H 型上装"
        if "高腰" in bf:
            return -1.0, "身形：苹果型腰腹处不宜强调高腰线"
    if "倒三角" in shape:
        if "阔腿" in bt or "宽松" in bf:
            return 2.0, "身形：宽松下装平衡较宽的肩部"
    if "沙漏" in shape and ("高腰" in bf or "修身" in tf):
        return 2.0, "身形：突出腰线，展现沙漏型曲线"
    if "H" in shape and ("高腰" in bf or "短款" in tf):
        return 2.0, "身形：H 型用高腰线或短上衣制造腰部曲线"
    return 0.0, None


def rule_season_color(combo, by_cat, ctx) -> RuleResult:
    skin = ctx.get("skin_tone", "") or ""
    face = by_cat.get("tops") or by_cat.get("one_piece") or by_cat.get("outerwear")
    if not face:
        return 0.0, None
    temp = face.color_temp or ""
    if "暖" in skin and "暖" in temp:
        return 1.5, f"肤色：{face.primary_color}靠近脸部，衬暖调肤色"
    if "冷" in skin and "冷" in temp:
        return 1.5, f"肤色：{face.primary_color}靠近脸部，衬冷调肤色"
    return 0.0, None


RULES = [
    rule_proportion,
    rule_color_60_30_10,
    rule_one_focal_point,
    rule_third_piece,
    rule_formality,
    rule_texture,
    rule_body_shape,
    rule_season_color,
]


def evaluate(combo: List[Any], ctx: Dict[str, Any]) -> Tuple[float, List[str], List[str]]:
    """Returns (total delta, strengths, problems)."""
    by_cat = {g.category: g for g in combo}
    total, good, bad = 0.0, [], []
    for rule in RULES:
        delta, note = rule(combo, by_cat, ctx)
        total += delta
        if not note:
            continue
        if delta > 0:
            good.append(note)
        else:  # violations and zero-score suggestions both go to the reviewer
            bad.append(note)
    return total, good, bad


_FEMALE_KEYWORDS = (
    "高跟", "细跟", "猫跟", "坡跟", "玛丽珍", "芭蕾", "穆勒",
    "半身裙", "百褶裙", "伞裙", "包臀裙", "a字裙", "连衣裙", "吊带裙", "碎花裙", "背带裙", "旗袍", "纱裙",
    "吊带", "抹胸", "露脐", "露肩", "一字肩", "蕾丝", "荷叶边", "雪纺", "缎面半", "女款", "女装",
)
_MALE_KEYWORDS = ("男款", "男装", "男士", "领带", "商务男")


def infer_target_gender(
    name: str = "",
    category: str = "",
    sub_category: str = "",
    ai_description: str = "",
    style_tags: Optional[List[str]] = None,
) -> str:
    """Infer whether a garment is 'female', 'male', or 'unisex'."""
    text = f"{name} {sub_category} {ai_description} {' '.join(style_tags or [])}".lower()
    if any(k in text for k in _FEMALE_KEYWORDS):
        return "female"
    if category == "one_piece" and "工装连体" not in text:
        return "female"
    if any(k in text for k in _MALE_KEYWORDS):
        return "male"
    return "unisex"


def resolve_profile_gender(profile: Any) -> str:
    """Return 'male', 'female', or 'unisex' from UserProfile."""
    g = (getattr(profile, "gender", None) or "").strip().lower()
    if g in ("male", "female"):
        return g
    if g == "unisex":
        # Check legacy gender_style only when gender wasn't explicitly chosen
        style = getattr(profile, "gender_style", "") or ""
        if "男" in style and "女" not in style:
            return "male"
        if "女" in style and "男" not in style and "中性" not in style:
            return "female"
        return "unisex"
    style = getattr(profile, "gender_style", "") or ""
    if "男" in style and "女" not in style:
        return "male"
    if "女" in style and "男" not in style and "中性" not in style:
        return "female"
    return "unisex"


def filter_garments_by_gender(
    garments: List[Any],
    user_gender: str,
    must_include_ids: Optional[List[int]] = None,
) -> List[Any]:
    """Filter out items incompatible with user's gender unless explicitly requested."""
    if user_gender not in ("male", "female"):
        return garments
    must = set(must_include_ids or [])
    out = []
    for g in garments:
        if g.id in must:
            out.append(g)
            continue
        tg = (getattr(g, "target_gender", None) or "").strip().lower()
        if not tg:
            tg = infer_target_gender(g.name, g.category, g.sub_category, g.ai_description, g.style_tags)
        if user_gender == "male" and tg == "female":
            continue
        if user_gender == "female" and tg == "male":
            continue
        out.append(g)
    return out
