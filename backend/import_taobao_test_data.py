from __future__ import annotations

"""
从淘宝商品图批量导入衣橱测试数据。

流程：
1. 读取 data/import/all_candidates.json（由浏览器采集得到的商品图 URL 列表）
2. 并发下载候选图，按“白底影棚图优先 + 同关键词轮询”挑选，控制每个大类的数量
3. 去重（dhash）、缩放、保存原图；调用 u2netp 抠图、提取主辅色
4. 写入 garments 表，图片路径与前端 /images/... 约定保持一致
5. 已导入的商品 token 记入 data/import/imported_state.json，可重复运行续传

用法：
    ./.venv/bin/python -m backend.import_taobao_test_data
"""

import io
import json
import sys
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np
from PIL import Image, ImageOps

from .database import IMAGES_DIR, SessionLocal
from .models import Garment
from .services.image_proc import (
    _run_fashion_parser,
    _run_u2netp_salient_matting,
    extract_garment_colors,
)

BASE_DIR = Path(__file__).resolve().parent.parent
IMPORT_DIR = BASE_DIR / "data" / "import"
CANDIDATES_PATH = IMPORT_DIR / "all_candidates.json"
STATE_PATH = IMPORT_DIR / "imported_state.json"

# 每个大类导入数量
TARGETS: Dict[str, int] = {
    "tops": 20,
    "outerwear": 16,
    "bottoms": 16,
    "one_piece": 14,
    "shoes": 16,
    "accessories": 20,
}

# 每个关键词最多贡献的件数，避免某个子类刷屏
MAX_PER_KEYWORD = 12

# 关键词 -> (子类, 材质, 版型, 季节, 最低温, 最高温)
KW_META: Dict[str, Tuple[str, str, str, List[str], int, int]] = {
    "针织衫": ("针织衫", "羊毛羊绒混纺", "合身", ["春", "秋", "冬"], 6, 20),
    "衬衫": ("衬衫", "高支纯棉/亚麻", "宽松", ["春", "夏", "秋"], 14, 27),
    "T恤": ("T恤", "精梳纯棉", "合身", ["春", "夏", "秋"], 20, 32),
    "卫衣": ("卫衣", "纯棉毛圈", "宽松", ["春", "秋", "冬"], 8, 21),
    "西装外套": ("西装外套", "精纺羊毛混纺", "宽松", ["春", "秋", "冬"], 10, 22),
    "风衣": ("风衣", "防风棉/混纺", "宽松", ["春", "秋"], 12, 22),
    "毛呢大衣": ("大衣", "羊毛呢", "宽松", ["秋", "冬"], 0, 14),
    "夹克": ("夹克", "斜纹棉/尼龙", "宽松", ["春", "秋"], 8, 20),
    "羽绒服": ("羽绒服", "90白鸭绒", "宽松", ["冬"], -5, 10),
    "牛仔裤": ("牛仔裤", "水洗丹宁", "合身", ["春", "秋", "冬"], 5, 24),
    "阔腿裤": ("阔腿裤", "垂坠西装料", "宽松", ["春", "夏", "秋"], 12, 28),
    "半身裙": ("半身裙", "垂坠混纺", "合身", ["春", "夏", "秋"], 15, 28),
    "短裤": ("短裤", "纯棉斜纹", "合身", ["夏"], 22, 34),
    "连衣裙": ("连衣裙", "垂坠混纺", "合身", ["春", "夏", "秋"], 16, 30),
    "吊带裙": ("吊带裙", "真丝/雪纺", "合身", ["夏"], 20, 34),
    "连体裤": ("连体裤", "混纺", "合身", ["春", "夏", "秋"], 15, 28),
    "小白鞋": ("板鞋", "头层牛皮", "合身", ["春", "夏", "秋", "冬"], 5, 30),
    "乐福鞋": ("乐福鞋", "头层牛皮", "合身", ["春", "夏", "秋"], 8, 28),
    "短靴": ("短靴", "头层小牛皮", "合身", ["秋", "冬"], 0, 18),
    "凉鞋": ("凉鞋", "软牛皮", "合身", ["夏"], 22, 35),
    "高跟鞋": ("高跟鞋", "漆皮/羊皮", "合身", ["春", "夏", "秋"], 12, 30),
    "托特包": ("托特包", "头层粒面牛皮", "合身", ["春", "夏", "秋", "冬"], 0, 35),
    "斜挎包": ("斜挎包", "头层牛皮", "合身", ["春", "夏", "秋", "冬"], 0, 35),
    "围巾": ("围巾", "羊毛羊绒", "合身", ["秋", "冬"], -5, 18),
    "棒球帽": ("棒球帽", "纯棉斜纹", "合身", ["春", "夏", "秋", "冬"], 5, 35),
    "墨镜": ("墨镜", "板材镜架", "合身", ["春", "夏", "秋"], 10, 35),
    "腰带": ("腰带", "头层牛皮", "合身", ["春", "夏", "秋", "冬"], 0, 35),
}

CAT_STYLE: Dict[str, List[str]] = {
    "tops": ["日常百搭", "Clean Fit", "叠穿打底"],
    "outerwear": ["通勤气场", "层次叠穿", "都市廓形"],
    "bottoms": ["优化比例", "高腰显腿长", "日常百搭"],
    "one_piece": ["约会看展", "法式松弛感", "一条出门"],
    "shoes": ["日常百搭", "复古质感", "通勤舒适"],
    "accessories": ["点睛配饰", "质感通勤", "日常百搭"],
}

CAT_OCCASIONS: Dict[str, List[str]] = {
    "tops": ["日常通勤", "周末休闲"],
    "outerwear": ["日常通勤", "约会看展"],
    "bottoms": ["日常通勤", "周末休闲"],
    "one_piece": ["约会看展", "周末休闲"],
    "shoes": ["日常通勤", "周末休闲"],
    "accessories": ["日常通勤", "约会看展"],
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://s.taobao.com/",
}


def dhash(img: Image.Image, size: int = 8) -> int:
    g = np.asarray(
        img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS),
        dtype=np.int16,
    )
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    v = 0
    for b in bits:
        v = (v << 1) | int(b)
    return v


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def border_white_ratio(img: Image.Image, margin: float = 0.04) -> float:
    """判断是否白底/影棚图：取四周一圈像素，统计接近纯白的比例。"""
    rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
    h, w, _ = rgb.shape
    mx, my = max(1, int(w * margin)), max(1, int(h * margin))
    strips = [
        rgb[:my, :, :],
        rgb[h - my :, :, :],
        rgb[:, :mx, :],
        rgb[:, w - mx :, :],
    ]
    px = np.concatenate([s.reshape(-1, 3) for s in strips], axis=0)
    if px.size == 0:
        return 0.0
    white = (px.min(axis=1) >= 228) & ((px.max(axis=1) - px.min(axis=1)) <= 14)
    return float(white.mean())


def fetch_one(client: httpx.Client, item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        r = client.get(item["url"], timeout=20.0)
        if r.status_code != 200 or len(r.content) < 8000:
            return None
        img = Image.open(io.BytesIO(r.content))
        img = ImageOps.exif_transpose(img).convert("RGB")
        w, h = img.size
        if min(w, h) < 500:
            return None
        return {
            "item": item,
            "bytes": r.content,
            "img": img,
            "w": w,
            "h": h,
            "white": border_white_ratio(img),
            "hash": dhash(img),
        }
    except Exception:
        return None


def round_robin(cands: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in cands:
        groups[c["kw"]].append(c)
    ordered: List[Dict[str, Any]] = []
    while groups:
        for kw in list(groups.keys()):
            if groups[kw]:
                ordered.append(groups[kw].pop(0))
            if not groups[kw]:
                del groups[kw]
    return ordered


def pick(records: List[Dict[str, Any]], target: int) -> List[Dict[str, Any]]:
    """每个关键词轮询取图，优先白底影棚图；同时做 dhash 去重。"""
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in records:
        groups[r["item"]["kw"]].append(r)
    for kw in groups:
        groups[kw].sort(key=lambda r: (-r["white"], -(r["w"] * r["h"])))

    chosen: List[Dict[str, Any]] = []
    hashes: List[int] = []
    counts: Dict[str, int] = defaultdict(int)

    while len(chosen) < target and groups:
        progressed = False
        for kw in list(groups.keys()):
            pool = groups[kw]
            while pool and counts[kw] < MAX_PER_KEYWORD:
                r = pool.pop(0)
                if any(hamming(r["hash"], h) <= 6 for h in hashes):
                    continue
                hashes.append(r["hash"])
                counts[kw] += 1
                chosen.append(r)
                progressed = True
                break
            if counts[kw] >= MAX_PER_KEYWORD or not pool:
                del groups[kw]
            if len(chosen) >= target:
                break
        if not progressed and not groups:
            break
    return chosen


def clean_components(cut: Image.Image) -> Tuple[Image.Image, float]:
    """只保留面积足够的前景连通块，去掉价格贴纸、水印、碎屑。返回(图, 最大块占比)。"""
    rgba = np.asarray(cut.convert("RGBA"))
    alpha = rgba[:, :, 3]
    h, w = alpha.shape
    scale = 3
    sw, sh = max(1, w // scale), max(1, h // scale)
    small = (
        np.asarray(
            Image.fromarray(alpha).resize((sw, sh), Image.Resampling.NEAREST)
        )
        > 110
    )
    total = int(small.sum())
    lab = np.zeros((sh, sw), dtype=np.int16)
    comps: List[Tuple[int, int]] = []
    cur = 0
    for y0 in range(sh):
        for x0 in range(sw):
            if small[y0, x0] and lab[y0, x0] == 0:
                cur += 1
                cnt = 0
                dq = [(y0, x0)]
                lab[y0, x0] = cur
                while dq:
                    y, x = dq.pop()
                    cnt += 1
                    for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                        if 0 <= ny < sh and 0 <= nx < sw and small[ny, nx] and lab[ny, nx] == 0:
                            lab[ny, nx] = cur
                            dq.append((ny, nx))
                comps.append((cur, cnt))
    if not comps:
        return cut, 0.0

    min_area = max(30, int(total * 0.02))
    keep_ids = [cid for cid, cnt in comps if cnt >= min_area]
    keep_small = np.isin(lab, keep_ids)
    keep_mask = (
        np.asarray(
            Image.fromarray(keep_small.astype(np.uint8) * 255).resize(
                (w, h), Image.Resampling.BILINEAR
            )
        )
        > 127
    )
    out = rgba.copy()
    out[:, :, 3] = np.where(keep_mask, alpha, 0)
    best = max(cnt for _, cnt in comps)
    return Image.fromarray(out), float(best / max(total, 1))


def cutout_stats(cut: Image.Image) -> Tuple[float, float, float]:
    """返回 (前景覆盖率, 填充率, 主色占比)。"""
    rgba = np.asarray(cut.convert("RGBA"))
    alpha = rgba[:, :, 3]
    fg = alpha > 180
    cov = float(fg.mean())
    ys, xs = np.where(fg)
    if len(ys) < 100:
        return cov, 0.0, 1.0
    bbox = (ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1)
    fill = float(len(ys) / max(1, bbox))
    px = rgba[fg][:, :3].astype(np.int16)
    q = (px // 32)
    keys = q[:, 0] * 64 + q[:, 1] * 8 + q[:, 2]
    _, counts = np.unique(keys, return_counts=True)
    dom = float(counts.max() / max(1, len(keys)))
    return cov, fill, dom


def person_ratio(img: Image.Image) -> float:
    """用 FASHN 人体解析判断是否为模特/人体图：脸+头发+手臂占比。"""
    res = _run_fashion_parser(img)
    if res is None:
        return 0.0
    pred_map, _, schema = res
    cls = [schema["face"], schema["hair"]] + list(schema["arms"])
    return float(np.isin(pred_map, cls).mean())


def main() -> int:
    if not CANDIDATES_PATH.exists():
        print(f"[ERR] 缺少候选文件 {CANDIDATES_PATH}")
        return 1

    cands = json.loads(CANDIDATES_PATH.read_text())
    state = json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {"tokens": [], "rejected": []}
    imported_tokens = set(state.get("tokens", []))
    rejected_tokens = set(state.get("rejected", []))

    by_cat: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in cands:
        t = c.get("token")
        if c["cat"] in TARGETS and t not in imported_tokens and t not in rejected_tokens:
            by_cat[c["cat"]].append(c)

    db = SessionLocal()
    total = 0
    try:
        with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
            for cat, target in TARGETS.items():
                pool = round_robin(by_cat[cat])
                sample = pool[: max(70, target * 6)]

                with ThreadPoolExecutor(max_workers=8) as ex:
                    fetched = [r for r in ex.map(lambda x: fetch_one(client, x), sample) if r]

                print(f"[{cat}] 候选 {len(by_cat[cat])}，下载成功 {len(fetched)}，目标 {target}", flush=True)
                chosen = pick(fetched, int(target * 3))
                added_cat = 0
                skipped = 0

                for rec in chosen:
                    if added_cat >= target:
                        break
                    item = rec["item"]
                    img = rec["img"].copy()

                    person = person_ratio(img)
                    if person > 0.025:
                        skipped += 1
                        rejected_tokens.add(item["token"])
                        continue

                    cut_img = _run_u2netp_salient_matting(img) or img.convert("RGBA")
                    cut_img, main_share = clean_components(cut_img)
                    cov, fill, dom = cutout_stats(cut_img)

                    ok = (
                        0.05 <= cov <= 0.78
                        and main_share >= 0.50
                        and not (fill >= 0.93 and dom >= 0.88)
                    )
                    if not ok:
                        skipped += 1
                        rejected_tokens.add(item["token"])
                        continue

                    colors = extract_garment_colors(cut_img, ambient_gain=1.0)
                    kw = item["kw"]
                    sub, material, fit, seasons, tmin, tmax = KW_META[kw]
                    name = f"{colors['primary_color']}{sub}"
                    prefer_original = rec["white"] < 0.55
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
                            prefer_original=prefer_original,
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
                            style_tags=CAT_STYLE[cat],
                            occasions=CAT_OCCASIONS[cat],
                            ai_description=(
                                f"淘宝在售单品「{name}」，{colors['primary_color']}（{colors['color_temp']}）主调，"
                                f"{material}材质，{fit}版型，适合{'/'.join(seasons)}穿着。"
                                f"图片采集自淘宝商品图，作为衣橱测试数据。"
                            ),
                            wear_count=0,
                            is_favorite=(added_cat % 8 == 0),
                            is_demo=False,
                        )
                    )
                    imported_tokens.add(item["token"])
                    added_cat += 1
                    total += 1

                    if total % 10 == 0:
                        db.commit()
                        STATE_PATH.write_text(
                            json.dumps(
                                {"tokens": sorted(imported_tokens), "rejected": sorted(rejected_tokens)},
                                ensure_ascii=False,
                            )
                        )
                        print(f"  ... 已写入 {total}", flush=True)

                db.commit()
                print(f"[{cat}] 实际导入 {added_cat}/{target}，质量跳过 {skipped}", flush=True)
                STATE_PATH.write_text(
                    json.dumps(
                        {"tokens": sorted(imported_tokens), "rejected": sorted(rejected_tokens)},
                        ensure_ascii=False,
                    )
                )

        print(f"[DONE] 共导入 {total} 件淘宝测试单品")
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
    try:
        from backend.auth import script_scope
    except ImportError:  # run as a module: python -m backend.xxx
        from .auth import script_scope
    with script_scope():
        code = main()
    sys.exit(code)
