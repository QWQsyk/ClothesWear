"""
Flag garments whose AI tags look doubtful, so the user can review them in one place.
Cheap string/number checks only; confirmed garments are never flagged.
"""
from __future__ import annotations

from typing import List

CAT_CN = {
    "tops": "上衣", "outerwear": "外套", "bottoms": "下装",
    "one_piece": "连衣裙", "shoes": "鞋履", "accessories": "配饰",
}

# keyword in the name -> categories it is compatible with
_NAME_HINTS = [
    (("羽绒", "大衣", "风衣", "夹克", "棉服", "冲锋衣", "皮衣", "外套", "西装外套", "派克"), {"outerwear"}),
    (("连衣裙", "连体", "背带裙"), {"one_piece"}),
    (("裤", "裙"), {"bottoms", "one_piece"}),
    (("鞋", "靴"), {"shoes"}),
    (("包", "墨镜", "帽", "围巾", "腰带", "项链", "耳环"), {"accessories"}),
    (("衬衫", "T恤", "卫衣", "毛衣", "针织衫", "背心", "吊带", "打底衫", "polo"), {"tops", "outerwear"}),
]


def review_reasons(g) -> List[str]:
    if getattr(g, "tags_confirmed", False) or getattr(g, "is_demo", False):
        return []
    from .ai_engine import _color_family
    from .tryon import _families_compatible

    reasons: List[str] = []
    name = g.name or ""
    cat = g.category or ""
    for words, cats in _NAME_HINTS:
        hit = next((w for w in words if w in name), None)
        if hit:  # first matching rule decides
            if cat not in cats:
                reasons.append(f"名称含「{hit}」，类别却是{CAT_CN.get(cat, cat)}")
            break

    name_fam = _color_family(name)
    color_fam = _color_family(g.primary_color or "")
    if name_fam != "other" and color_fam != "other" and not _families_compatible(name_fam, color_fam):
        reasons.append(f"名称里的颜色和主色「{g.primary_color}」对不上")

    lo, hi = g.temp_min, g.temp_max
    if lo is None or hi is None or hi - lo < 5:
        reasons.append("适宜温度区间过窄或缺失")
    elif cat == "outerwear" and lo >= 20:
        reasons.append(f"外套标的适宜温度偏高（{lo}~{hi}°C）")
    elif cat in ("tops", "one_piece", "bottoms") and hi <= 5:
        reasons.append(f"适宜温度偏低（{lo}~{hi}°C）")

    if not (g.material or "").strip():
        reasons.append("缺少材质")
    if not (g.seasons or []):
        reasons.append("没有标适合季节")
    return reasons
