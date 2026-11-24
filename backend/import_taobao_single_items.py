from __future__ import annotations

"""
补充导入“单品白底图”：衣服 / 裤子 / 鞋子，要求
- 白底或浅色纯净背景（无场景、无模特）
- 画面里只有一件单品（不能是多件搭配、色卡、拼图）
- 季节与风格覆盖更全

复用 import_taobao_test_data 里的下载、抠图、色彩、质量指标。
"""

import json
import re
import sys
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx
import numpy as np
from PIL import Image

from .database import IMAGES_DIR, SessionLocal
from .import_taobao_test_data import (
    CAT_OCCASIONS,
    CAT_STYLE,
    HEADERS,
    KW_META,
    clean_components,
    cutout_stats,
    fetch_one,
    round_robin,
)
from .models import Garment
from .services.image_proc import (
    _run_fashion_parser,
    _run_u2netp_salient_matting,
    extract_garment_colors,
)

BASE_DIR = Path(__file__).resolve().parent.parent
IMPORT_DIR = BASE_DIR / "data" / "import"
STATE_PATH = IMPORT_DIR / "imported_state.json"

CAND_FILES = [
    "style_candidates_3.json",
    "style_candidates_1.json",
    "style_candidates_2.json",
    "all_candidates.json",
    "single_candidates.json",
    "single_candidates_2.json",
]

# 本批次只采这些新风格关键词，避免重复已有风格
ONLY_KW = {
    "白底 玛丽珍鞋",
    "白底图 玛丽珍鞋",
    "白底 老爹鞋",
    "白底 马丁靴",
    "白底 长筒靴",
    "白底 乐福鞋 女",
    "白底 雪纺衬衫",
    "白底 呢子大衣",
    "白底 西装裤 直筒",
}

# 补充关键词 -> 基础子类（沿用原 KW_META 的季节/材质设定）
KW_ALIAS = {
    "白底图 针织衫": "针织衫",
    "白底图 衬衫": "衬衫",
    "白底图 卫衣": "卫衣",
    "白底图 西装外套": "西装外套",
    "白底图 羽绒服": "羽绒服",
    "平铺 大衣": "毛呢大衣",
    "白底图 牛仔裤": "牛仔裤",
    "牛仔裤 平铺": "牛仔裤",
    "阔腿裤 平铺": "阔腿裤",
    "休闲裤 白底": "休闲裤",
    "白底图 板鞋": "小白鞋",
    "乐福鞋 平铺": "乐福鞋",
    "短靴 白底": "短靴",
    "白底 针织开衫": "针织开衫",
    "平铺 真丝衬衫": "真丝衬衫",
    "白底 高领毛衣": "高领毛衣",
    "平铺 牛仔外套": "牛仔外套",
    "白底 冲锋衣": "冲锋衣",
    "白底 西装外套 女": "西装外套",
    "平铺 大衣 女": "毛呢大衣",
    "白底 西装裤": "西装裤",
    "平铺 工装裤": "工装裤",
    "白底 灯芯绒裤": "灯芯绒裤",
    "平铺 运动裤": "运动裤",
    "白底 切尔西短靴": "切尔西靴",
    "平铺 玛丽珍鞋": "玛丽珍鞋",
    "白底 帆布鞋": "帆布鞋",
    "平铺 跑鞋": "跑鞋",
    "白底 玛丽珍鞋": "玛丽珍鞋",
    "白底图 玛丽珍鞋": "玛丽珍鞋",
    "白底 老爹鞋": "老爹鞋",
    "白底 马丁靴": "马丁靴",
    "白底 长筒靴": "长筒靴",
    "白底 乐福鞋 女": "乐福鞋",
    "白底 雪纺衬衫": "雪纺衬衫",
    "白底 呢子大衣": "毛呢大衣",
    "白底 西装裤 直筒": "西装裤",
}

# 新增子类的基础属性
EXTRA_META: Dict[str, Tuple[str, str, str, List[str], int, int]] = {
    "休闲裤": ("休闲裤", "棉质斜纹", "合身", ["春", "秋", "冬"], 8, 26),
    "针织开衫": ("针织开衫", "羊毛混纺", "合身", ["春", "秋", "冬"], 8, 22),
    "真丝衬衫": ("真丝衬衫", "真丝/醋酸", "宽松", ["春", "夏", "秋"], 16, 28),
    "高领毛衣": ("高领毛衣", "羊绒混纺", "合身", ["秋", "冬"], 0, 16),
    "牛仔外套": ("牛仔外套", "水洗丹宁", "宽松", ["春", "秋"], 10, 24),
    "冲锋衣": ("冲锋衣", "防泼水尼龙", "宽松", ["春", "秋", "冬"], 0, 20),
    "西装裤": ("西装裤", "精纺羊毛混纺", "合身", ["春", "秋", "冬"], 8, 24),
    "工装裤": ("工装裤", "纯棉斜纹", "宽松", ["春", "秋"], 8, 24),
    "灯芯绒裤": ("灯芯绒裤", "棉质灯芯绒", "合身", ["秋", "冬"], 2, 18),
    "运动裤": ("运动裤", "棉混纺", "宽松", ["春", "秋", "冬"], 5, 24),
    "切尔西靴": ("切尔西靴", "头层牛皮", "合身", ["秋", "冬"], 0, 18),
    "玛丽珍鞋": ("玛丽珍鞋", "漆皮/羊皮", "合身", ["春", "夏", "秋"], 12, 28),
    "帆布鞋": ("帆布鞋", "帆布", "合身", ["春", "夏", "秋"], 12, 30),
    "跑鞋": ("跑鞋", "网面透气", "合身", ["春", "夏", "秋", "冬"], 0, 28),
    "老爹鞋": ("老爹鞋", "拼接皮革网布", "偏大", ["春", "秋", "冬"], 2, 24),
    "马丁靴": ("马丁靴", "头层牛皮", "合身", ["秋", "冬"], 0, 16),
    "长筒靴": ("长筒靴", "弹力绒/牛皮", "合身", ["秋", "冬"], -2, 14),
    "雪纺衬衫": ("雪纺衬衫", "雪纺/人造丝", "宽松", ["春", "夏", "秋"], 18, 30),
}

# 按风格给标签，避免整批都是同一个调性
STYLE_BY_SUB: Dict[str, List[str]] = {
    "针织开衫": ["法式松弛", "温柔叠穿", "春秋外搭"],
    "真丝衬衫": ["轻熟通勤", "高级光泽", "气质"],
    "高领毛衣": ["极简智性", "秋冬内搭"],
    "牛仔外套": ["复古街头", "中性廓形"],
    "冲锋衣": ["户外机能", "城市通勤"],
    "西装外套": ["正装通勤", "干练气场"],
    "毛呢大衣": ["气质大衣", "通勤正式"],
    "西装裤": ["正装通勤", "利落垂坠"],
    "工装裤": ["工装街头", "多口袋机能"],
    "灯芯绒裤": ["复古质感", "秋冬暖调"],
    "运动裤": ["运动休闲", "束脚利落"],
    "切尔西靴": ["英伦复古", "通勤"],
    "玛丽珍鞋": ["法式复古", "甜美"],
    "帆布鞋": ["青春休闲", "街头"],
    "跑鞋": ["运动机能", "轻量"],
    "老爹鞋": ["Y2K 复古", "增高显腿长"],
    "马丁靴": ["摇滚复古", "秋冬飒气"],
    "长筒靴": ["气场长靴", "秋冬氛围"],
    "雪纺衬衫": ["法式轻熟", "柔雾通勤"],
}

TARGETS = {
    "tops": 2,
    "outerwear": 2,
    "bottoms": 2,
    "shoes": 8,
}

MAX_PER_KW = 3
MAX_PER_SUB = 2
POOL_PER_CAT = 420


def kw_meta(kw: str):
    base = KW_ALIAS.get(kw, kw)
    return EXTRA_META.get(base) or KW_META[base]


def _url_token(url: str) -> str:
    m = re.search(r"(O1CN[0-9A-Za-z]+)", url)
    return m.group(1) if m else url


def _cls_id(v):
    return int(v[0]) if isinstance(v, (list, tuple)) else int(v)


def analyze(img: Image.Image) -> Dict[str, Any]:
    """一次解析拿到：人体占比、各衣物类占比。"""
    res = _run_fashion_parser(img)
    if res is None:
        return {"person": 0.0, "shares": {}}
    pm, _, sc = res
    person = float(np.isin(pm, [sc["face"], sc["hair"]] + list(sc["arms"])).mean())
    names = {
        "top": _cls_id(sc["top"]),
        "dress": _cls_id(sc["dress"]),
        "skirt": _cls_id(sc["skirt"]),
        "pants": _cls_id(sc["pants"]),
        "shoes": _cls_id(sc["shoes"]),
    }
    cloth_ids = list(names.values())
    m = np.isin(pm, cloth_ids)
    tot = max(1, int(m.sum()))
    shares = {k: float((pm == v).sum() / tot) for k, v in names.items()}
    return {"person": person, "shares": shares}


def expected_keys(cat: str) -> set:
    if cat in ("tops", "outerwear"):
        return {"top", "dress"} if cat == "outerwear" else {"top"}
    if cat == "bottoms":
        return {"pants"}
    if cat == "shoes":
        return {"shoes"}
    return set()


def main() -> int:
    cands: List[Dict[str, Any]] = []
    seen = set()
    for f in CAND_FILES:
        p = IMPORT_DIR / f
        if not p.exists():
            continue
        for x in json.loads(p.read_text()):
            x["token"] = x.get("token") or _url_token(x["url"])
            if x["token"] in seen:
                continue
            seen.add(x["token"])
            cands.append(x)

    state = json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {"tokens": [], "rejected": []}
    used = set(state.get("tokens", [])) | set(state.get("rejected", []))
    imported_tokens = set(state.get("tokens", []))
    rejected_tokens = set(state.get("rejected", []))

    by_cat: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in cands:
        if ONLY_KW and c.get("kw") not in ONLY_KW:
            continue
        if c["cat"] in TARGETS and c.get("token") not in used:
            by_cat[c["cat"]].append(c)

    db = SessionLocal()
    total = 0
    try:
        with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
            for cat, target in TARGETS.items():
                pool = round_robin(by_cat[cat])[:POOL_PER_CAT]
                with ThreadPoolExecutor(max_workers=8) as ex:
                    fetched = [r for r in ex.map(lambda x: fetch_one(client, x), pool) if r]

                # 只保留白底/浅底候选，并在关键词之间轮转取样，保证风格多样
                white_ok = [r for r in fetched if r["white"] >= 0.85]
                groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
                for r in white_ok:
                    groups[r["item"]["kw"]].append(r)
                for g in groups.values():
                    g.sort(key=lambda r: (-r["white"], -(r["w"] * r["h"])))
                white_ok = []
                kw_counts = {k: len(v) for k, v in groups.items()}
                while any(groups.values()):
                    for k in list(groups):
                        if groups[k]:
                            white_ok.append(groups[k].pop(0))

                print(f"[{cat}] 候选 {len(by_cat[cat])}，下载 {len(fetched)}，白底 {len(white_ok)} "
                      f"{kw_counts}", flush=True)

                added = 0
                skipped = 0
                keywords_used: Dict[str, int] = defaultdict(int)
                sub_used: Dict[str, int] = defaultdict(int)

                for rec in white_ok:
                    if added >= target:
                        break
                    item = rec["item"]
                    if keywords_used[item["kw"]] >= MAX_PER_KW:
                        continue
                    if sub_used[kw_meta(item["kw"])[0]] >= MAX_PER_SUB:
                        continue
                    img = rec["img"].copy()

                    info = analyze(img)
                    person_max = 0.03 if cat == "shoes" else 0.012
                    if info["person"] > person_max:
                        skipped += 1
                        continue
                    shares = info["shares"]
                    if shares:
                        dom_k, dom_v = max(shares.items(), key=lambda kv: kv[1])
                        if dom_v < 0.90 or dom_k not in expected_keys(cat):
                            skipped += 1
                            continue
                        second = sorted(shares.values(), reverse=True)
                        if len(second) > 1 and second[1] > 0.07:
                            skipped += 1
                            continue

                    cut_img = _run_u2netp_salient_matting(img) or img.convert("RGBA")
                    cut_img, main_share = clean_components(cut_img)
                    cov, fill, domc = cutout_stats(cut_img)
                    cov_min = 0.035 if cat == "shoes" else 0.06
                    if not (cov_min <= cov <= 0.68 and main_share >= 0.85 and not (fill >= 0.93 and domc >= 0.9)):
                        skipped += 1
                        continue

                    colors = extract_garment_colors(cut_img, ambient_gain=1.0)
                    sub, material, fit, seasons, tmin, tmax = kw_meta(item["kw"])
                    name = f"{colors['primary_color']}{sub}"
                    uid = uuid.uuid4().hex[:10]
                    orig_name = f"taobao_{uid}.png"
                    cut_name = f"taobao_{uid}_cut.png"

                    img.thumbnail((1100, 1400), Image.Resampling.LANCZOS)
                    img.save(IMAGES_DIR / "originals" / orig_name, format="PNG", optimize=True)
                    cut_img.save(IMAGES_DIR / "cutouts" / cut_name, format="PNG", optimize=True)

                    db.add(
                        Garment(
                            name=name,
                            category=cat,
                            sub_category=sub,
                            original_image_path=f"/images/originals/{orig_name}",
                            cutout_image_path=f"/images/cutouts/{cut_name}",
                            prefer_original=False,
                            primary_color=colors["primary_color"],
                            primary_color_hex=colors["primary_color_hex"],
                            secondary_color=colors.get("secondary_color", ""),
                            secondary_color_hex=colors.get("secondary_color_hex", ""),
                            color_temp=colors["color_temp"],
                            material=material,
                            fit_type=fit,
                            seasons=seasons,
                            temp_min=tmin,
                            temp_max=tmax,
                            style_tags=STYLE_BY_SUB.get(sub, CAT_STYLE[cat]) + ["单品白底图"],
                            occasions=CAT_OCCASIONS[cat],
                            ai_description=(
                                f"淘宝白底单品图「{name}」，单件{colors['primary_color']}（{colors['color_temp']}）主调，"
                                f"{material}材质，{fit}版型，适合{'/'.join(seasons)}。无模特、无多件搭配，作为衣橱测试数据。"
                            ),
                            wear_count=(added * 2) % 7,
                            is_favorite=(added % 8 == 0),
                            is_demo=False,
                        )
                    )
                    db.commit()
                    imported_tokens.add(item["token"])
                    keywords_used[item["kw"]] += 1
                    sub_used[sub] += 1
                    added += 1
                    total += 1
                    if added % 5 == 0:
                        print(f"  {cat} +{added}", flush=True)

                print(f"[{cat}] 导入 {added}/{target}，跳过 {skipped}", flush=True)
                STATE_PATH.write_text(
                    json.dumps(
                        {"tokens": sorted(imported_tokens), "rejected": sorted(rejected_tokens)},
                        ensure_ascii=False,
                    )
                )

        print(f"[DONE] 新增 {total} 件单品")
        return 0
    finally:
        db.commit()
        db.close()
        STATE_PATH.write_text(
            json.dumps(
                {"tokens": sorted(imported_tokens), "rejected": sorted(rejected_tokens)},
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    sys.exit(main())
