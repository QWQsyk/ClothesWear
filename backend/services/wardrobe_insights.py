"""
Wardrobe diagnosis: what's missing, over-represented or never worn.
Pure statistics over the garment table — no model calls.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List

from ..models import Garment

CAT_CN = {
    "tops": "上衣", "outerwear": "外套", "bottoms": "下装",
    "one_piece": "连衣裙", "shoes": "鞋履", "accessories": "配饰",
}
FAMILY_CN = {
    "white": "白色系", "grey": "灰色系", "black": "黑色系", "beige": "米杏色系", "brown": "棕色系",
    "blue": "蓝色系", "green": "绿色系", "red": "红色系", "pink": "粉色系", "yellow": "黄色系",
    "purple": "紫色系", "orange": "橘色系", "other": "其他颜色",
}


def _family(name: str) -> str:
    from .ai_engine import _color_family  # read-only helper

    return _color_family(name or "")


_NEUTRAL = {"white", "grey", "black", "beige", "brown"}
# a representative colour name per family, used in shopping suggestions
FAMILY_EXAMPLE = {
    "black": "黑色", "grey": "灰色", "white": "白色/米白", "beige": "卡其/米杏", "brown": "驼色/棕色",
    "blue": "牛仔蓝/藏青", "green": "橄榄绿", "red": "酒红", "pink": "粉色", "yellow": "暖黄", "purple": "灰紫",
}


def _pair(c: str, t: str) -> float:
    """How easily a piece of family c combines with one of family t."""
    if c == t:
        return 0.7 if c in ("white", "beige") else 0.9  # tonal works, but all-pale reads washed out
    if c in _NEUTRAL or t in _NEUTRAL or {c, t} <= {"blue", "white", "grey", "black", "beige"}:
        return 1.0
    return 0.3


def best_colors_for(garments: List[Garment], partner_cats, own_cat: str, k: int = 2) -> List[str]:
    """Colour families that pair with the most partner pieces and aren't already common in own_cat."""
    partners = [_family(g.primary_color) for g in garments if g.category in partner_cats]
    owned = Counter(_family(g.primary_color) for g in garments if g.category == own_cat)
    cands = list(FAMILY_EXAMPLE)
    scored = sorted(
        cands,
        key=lambda c: -(sum(_pair(c, t) for t in partners) - 0.6 * owned.get(c, 0) * max(1, len(partners)) / 10
                        + (0.5 if c in _NEUTRAL or c == "blue" else 0)),
    )
    return scored[:k]


def _missing_types(garments: List[Garment], cat: str, types: List[tuple]) -> List[str]:
    text = " ".join(f"{g.name} {g.sub_category or ''}" for g in garments if g.category == cat)
    return [label for label, kws in types if not any(k in text for k in kws)]


_BOTTOM_TYPES = [("直筒牛仔裤", ("牛仔",)), ("垂感西装裤", ("西装裤", "西裤", "烟管")),
                 ("阔腿裤", ("阔腿",)), ("半身裙", ("半身裙", "百褶", "A字裙", "伞裙"))]
_SHOE_TYPES = [("休闲板鞋/运动鞋", ("板鞋", "运动鞋", "德训", "跑鞋", "帆布鞋", "老爹鞋")),
               ("通勤正式鞋（乐福鞋/浅口鞋）", ("乐福", "浅口", "高跟", "玛丽珍", "牛津")),
               ("防雨防寒的靴子", ("靴",))]


def diagnose(garments: List[Garment], today: datetime = None) -> List[Dict[str, Any]]:
    today = today or datetime.now()
    out: List[Dict[str, Any]] = []
    if not garments:
        return [{"level": "info", "title": "衣橱还是空的", "detail": "先上传几件常穿的衣服，推荐才有素材。"}]

    cats = Counter(g.category for g in garments)
    n = len(garments)

    # 1. Category balance
    uppers = cats["tops"] + cats["one_piece"]
    if cats["bottoms"] and uppers / max(1, cats["bottoms"]) > 2.5:
        colors = best_colors_for(garments, ("tops", "outerwear"), "bottoms")
        kinds = _missing_types(garments, "bottoms", _BOTTOM_TYPES)[:2] or ["直筒裤"]
        out.append({"level": "warn", "title": "下装偏少",
                    "detail": f"上衣 {uppers} 件，下装只有 {cats['bottoms']} 件，搭配时下装会频繁重复。补 1–2 条百搭下装性价比最高。",
                    "suggestion": f"优先买 {FAMILY_EXAMPLE[colors[0]]} 或 {FAMILY_EXAMPLE[colors[1]]} 的{'、'.join(kinds)}：和你现有上衣能搭的组合最多。"})
    if cats["shoes"] < 3:
        kinds = _missing_types(garments, "shoes", _SHOE_TYPES) or ["一双百搭休闲鞋"]
        colors = best_colors_for(garments, ("tops", "bottoms", "outerwear", "one_piece"), "shoes")
        out.append({"level": "warn", "title": "鞋履太少",
                    "detail": f"只有 {cats['shoes']} 双鞋，建议至少有一双休闲、一双正式、一双适合雨天的。",
                    "suggestion": f"还缺：{'、'.join(kinds)}。颜色选 {FAMILY_EXAMPLE[colors[0]]} 最好搭。"})
    if cats["outerwear"] == 0:
        colors = best_colors_for(garments, ("tops", "bottoms", "one_piece"), "outerwear")
        out.append({"level": "warn", "title": "没有外套", "detail": "降温或早晚温差大时推荐只能靠内搭。",
                    "suggestion": f"先买一件 {FAMILY_EXAMPLE[colors[0]]} 的风衣或夹克，春秋两季都能用。"})

    # 2. Temperature coverage
    outers = [g for g in garments if g.category == "outerwear"]
    if outers:
        coldest = min((g.temp_min if g.temp_min is not None else 10) for g in outers)
        if coldest > 0:
            colors = best_colors_for(garments, ("tops", "bottoms", "one_piece"), "outerwear")
            out.append({"level": "warn", "title": "缺适合 0°C 以下的外套",
                        "detail": f"现有外套最低只适合 {coldest}°C，真正的冬天（0°C 以下）需要一件羽绒服或厚呢大衣。",
                        "suggestion": f"选 {FAMILY_EXAMPLE[colors[0]]} 或 {FAMILY_EXAMPLE[colors[1]]} 的及膝羽绒服 / 厚呢大衣，和你的大部分衣服都能搭。"})
    hot_tops = [g for g in garments if g.category in ("tops", "one_piece") and (g.temp_max or 0) >= 30]
    if len(hot_tops) < 3:
        out.append({"level": "info", "title": "盛夏单品不多",
                    "detail": f"适合 30°C 以上的上装只有 {len(hot_tops)} 件。"})

    # 3. Colour concentration (clothing only)
    clothing = [g for g in garments if g.category not in ("shoes", "accessories")]
    fams = Counter(_family(g.primary_color) for g in clothing)
    if clothing:
        fam, cnt = fams.most_common(1)[0]
        if cnt / len(clothing) >= 0.4 and len(clothing) >= 8:
            accents = [c for c in ("blue", "green", "red", "brown", "yellow", "pink")
                       if c != fam and not fams.get(c)][:2] or ["blue"]
            out.append({"level": "info", "title": f"颜色集中在{FAMILY_CN.get(fam, fam)}",
                        "detail": f"{cnt}/{len(clothing)} 件衣服是{FAMILY_CN.get(fam, fam)}。整体统一好搭，但缺少点缀色，可以考虑一两件有颜色的单品做焦点。",
                        "suggestion": f"试试 {'或'.join(FAMILY_EXAMPLE[c] for c in accents)} 的针织衫、围巾或包，小面积点缀最安全。"})

    # 4. Near-duplicates: same category + colour family + sub-category
    groups: Dict[tuple, List[Garment]] = defaultdict(list)
    for g in clothing:
        groups[(g.category, _family(g.primary_color), (g.sub_category or "").strip())].append(g)
    dups = sorted((v for v in groups.values() if len(v) >= 3), key=len, reverse=True)
    for grp in dups[:3]:
        g0 = grp[0]
        out.append({"level": "info", "title": f"撞款：{len(grp)} 件{FAMILY_CN.get(_family(g0.primary_color), '')}{g0.sub_category or CAT_CN.get(g0.category, '')}",
                    "detail": "、".join(g.name for g in grp[:5]) + ("等" if len(grp) > 5 else "") + "。买新衣服时可以避开这一类。"})

    # 5. Idle items
    idle = [g for g in garments if not (g.wear_count or 0)]
    if n >= 10 and len(idle) / n >= 0.5:
        out.append({"level": "info", "title": f"{len(idle)} 件从没穿过",
                    "detail": "生成穿搭时勾选「优先唤醒闲置未穿单品」，或考虑把确定不穿的清理掉。"})
    cutoff = (today - timedelta(days=90)).strftime("%Y-%m-%d")
    stale = [g for g in garments if g.last_worn_date and g.last_worn_date < cutoff]
    if stale:
        out.append({"level": "info", "title": f"{len(stale)} 件超过 90 天没穿",
                    "detail": "、".join(g.name for g in stale[:4]) + ("等" if len(stale) > 4 else "") + "。"})

    # 6. Season coverage
    for season in ("春", "夏", "秋", "冬"):
        up = sum(1 for g in garments if g.category in ("tops", "one_piece") and season in (g.seasons or []))
        lo = sum(1 for g in garments if g.category in ("bottoms", "one_piece") and season in (g.seasons or []))
        if n >= 10 and (up < 2 or lo < 2):
            out.append({"level": "info", "title": f"{season}季单品偏少",
                        "detail": f"标注适合{season}季的上装 {up} 件、下装 {lo} 件。"})

    order = {"warn": 0, "info": 1}
    return sorted(out, key=lambda d: order.get(d["level"], 2))
