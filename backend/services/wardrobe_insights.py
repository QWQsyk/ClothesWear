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
        out.append({"level": "warn", "title": "下装偏少",
                    "detail": f"上衣 {uppers} 件，下装只有 {cats['bottoms']} 件，搭配时下装会频繁重复。补 1–2 条百搭下装性价比最高。"})
    if cats["shoes"] < 3:
        out.append({"level": "warn", "title": "鞋履太少",
                    "detail": f"只有 {cats['shoes']} 双鞋，建议至少有一双休闲、一双正式、一双适合雨天的。"})
    if cats["outerwear"] == 0:
        out.append({"level": "warn", "title": "没有外套", "detail": "降温或早晚温差大时推荐只能靠内搭。"})

    # 2. Temperature coverage
    outers = [g for g in garments if g.category == "outerwear"]
    if outers:
        coldest = min((g.temp_min if g.temp_min is not None else 10) for g in outers)
        if coldest > 0:
            out.append({"level": "warn", "title": "缺适合 0°C 以下的外套",
                        "detail": f"现有外套最低只适合 {coldest}°C，真正的冬天（0°C 以下）需要一件羽绒服或厚呢大衣。"})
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
            out.append({"level": "info", "title": f"颜色集中在{FAMILY_CN.get(fam, fam)}",
                        "detail": f"{cnt}/{len(clothing)} 件衣服是{FAMILY_CN.get(fam, fam)}。整体统一好搭，但缺少点缀色，可以考虑一两件有颜色的单品做焦点。"})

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
