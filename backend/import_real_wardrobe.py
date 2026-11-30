from __future__ import annotations

import io
import sys
import uuid
from typing import Any, Dict, List, Optional, Tuple
import httpx
from PIL import Image, ImageOps

from .database import Base, IMAGES_DIR, SessionLocal, engine
from .models import Garment
from .services.image_proc import _run_u2netp_salient_matting, extract_garment_colors

TARGET_QUOTAS = {
    "tops": 26,
    "outerwear": 16,
    "bottoms": 20,
    "one_piece": 10,
    "shoes": 16,
    "accessories": 12,
}

# Map English articleType -> (category, zh_sub_category, material, fit_type, temp_min, temp_max, seasons)
ARTICLE_MAP: Dict[str, Tuple[str, str, str, str, int, int, List[str]]] = {
    # Tops (26)
    "Shirts": ("tops", "质感衬衫", "高支纯棉", "合身", 15, 27, ["春", "夏", "秋"]),
    "Tshirts": ("tops", "纯棉T恤", "精梳纯棉", "合身", 20, 32, ["春", "夏", "秋"]),
    "Tops": ("tops", "气质上衣", "亲肤雪纺/棉混纺", "合身", 18, 29, ["春", "夏", "秋"]),
    "Sweaters": ("tops", "软糯针织毛衣", "羊毛混纺针织", "合身", 6, 19, ["春", "秋", "冬"]),
    "Sweatshirts": ("tops", "廓形卫衣", "重磅纯棉毛圈", "宽松", 10, 21, ["春", "秋", "冬"]),
    "Tunics": ("tops", "宽松罩衫", "棉麻混纺", "宽松", 18, 28, ["春", "夏", "秋"]),
    # Outerwear (16)
    "Jackets": ("outerwear", "廓形夹克外套", "防风斜纹棉/尼龙", "宽松", 8, 20, ["春", "秋", "冬"]),
    "Blazers": ("outerwear", "精裁西装外套", "精纺羊毛西装料", "合身", 10, 22, ["春", "秋", "冬"]),
    "Coats": ("outerwear", "长款大衣风衣", "精纺毛呢/防风棉", "宽松", 2, 16, ["秋", "冬"]),
    "Shrug": ("outerwear", "轻薄开衫外套", "细腻针织棉", "宽松", 15, 24, ["春", "秋"]),
    "Waistcoat": ("outerwear", "马甲背心外套", "挺括混纺面料", "合身", 12, 22, ["春", "秋"]),
    "Nehru Jackets": ("outerwear", "立领短外套", "挺括精纺棉", "合身", 12, 22, ["春", "秋"]),
    # Bottoms (20)
    "Jeans": ("bottoms", "直筒丹宁牛仔裤", "复古水洗丹宁", "高腰", 8, 26, ["春", "夏", "秋", "冬"]),
    "Trousers": ("bottoms", "垂感休闲西装裤", "垂坠混纺西装料", "高腰", 10, 26, ["春", "夏", "秋", "冬"]),
    "Track Pants": ("bottoms", "松弛感运动卫裤", "亲肤纯棉毛圈", "宽松", 10, 24, ["春", "秋", "冬"]),
    "Shorts": ("bottoms", "百搭休闲短裤", "透气纯棉斜纹", "合身", 23, 35, ["夏"]),
    "Skirts": ("bottoms", "质感半身裙", "垂坠质感面料", "高腰", 16, 30, ["春", "夏", "秋"]),
    "Capris": ("bottoms", "七分休闲裤", "弹力棉混纺", "合身", 18, 30, ["春", "夏", "秋"]),
    # One-piece (10)
    "Dresses": ("one_piece", "优雅连衣裙", "轻盈垂感面料", "修身", 18, 31, ["春", "夏", "秋"]),
    "Jumpsuit": ("one_piece", "连体裤装", "挺括垂坠面料", "高腰", 17, 28, ["春", "夏", "秋"]),
    # Shoes (16)
    "Casual Shoes": ("shoes", "百搭休闲板鞋", "头层牛皮/帆布", "合身", 5, 30, ["春", "夏", "秋", "冬"]),
    "Sports Shoes": ("shoes", "轻盈慢跑运动鞋", "透气网面拼麂皮", "合身", 5, 30, ["春", "夏", "秋", "冬"]),
    "Formal Shoes": ("shoes", "经典正装皮鞋/乐福鞋", "抛光头层小牛皮", "合身", 5, 28, ["春", "夏", "秋", "冬"]),
    "Heels": ("shoes", "优雅细跟高跟鞋", "细腻羊皮/漆皮", "合身", 14, 32, ["春", "夏", "秋"]),
    "Flats": ("shoes", "法式浅口平底单鞋", "柔软小羊皮", "合身", 15, 30, ["春", "夏", "秋"]),
    "Sandals": ("shoes", "简约夏日凉鞋", "软牛皮", "合身", 22, 36, ["夏"]),
    "Boots": ("shoes", "复古短靴/切尔西靴", "头层牛皮", "合身", 0, 18, ["秋", "冬"]),
    # Accessories (12)
    "Handbags": ("accessories", "极简手提托特包", "头层植鞣牛皮", "合身", 0, 35, ["春", "夏", "秋", "冬"]),
    "Backpacks": ("accessories", "都市通勤双肩包", "高密耐磨尼龙/皮", "合身", 0, 35, ["春", "夏", "秋", "冬"]),
    "Clutches": ("accessories", "精致手拿包", "细腻皮具", "合身", 0, 35, ["春", "夏", "秋", "冬"]),
    "Messenger Bag": ("accessories", "复古斜挎邮差包", "植鞣皮/帆布", "合身", 0, 35, ["春", "夏", "秋", "冬"]),
    "Caps": ("accessories", "棒球帽/鸭舌帽", "水洗纯棉斜纹", "合身", 5, 35, ["春", "夏", "秋", "冬"]),
    "Belts": ("accessories", "质感真皮腰带", "头层牛皮配金属扣", "合身", 0, 35, ["春", "夏", "秋", "冬"]),
    "Scarves": ("accessories", "温暖围巾/丝巾", "羊毛/真丝", "合身", 0, 22, ["春", "秋", "冬"]),
    "Sunglasses": ("accessories", "复古墨镜", "板材镜架", "合身", 10, 38, ["春", "夏", "秋"]),
}

USAGE_STYLE_MAP = {
    "Formal": (["都市雅痞通勤", "极简智性 (Clean Fit)", "静奢老钱风"], ["日常通勤", "重要会议"]),
    "Smart Casual": (["极简智性 (Clean Fit)", "法式松弛感"], ["日常通勤", "约会看展", "周末休闲"]),
    "Casual": (["法式松弛感", "日常百搭", "温暖复古质感"], ["周末休闲", "日常通勤", "户外旅行"]),
    "Sports": (["运动松弛", "CityBoy/Girl 机能"], ["周末休闲", "户外旅行"]),
    "Party": (["高智感晚宴", "法式松弛感"], ["约会看展", "聚餐派对"]),
    "Ethnic": (["温暖复古质感", "东方美学"], ["约会看展", "周末休闲"]),
}


def fetch_dataset_rows(client: httpx.Client, dataset: str, offset: int, length: int = 100) -> List[Dict[str, Any]]:
    url = "https://datasets-server.huggingface.co/rows"
    params = {
        "dataset": dataset,
        "config": "default",
        "split": "train",
        "offset": offset,
        "length": length,
    }
    resp = client.get(url, params=params, timeout=30.0)
    resp.raise_for_status()
    return [r.get("row", {}) for r in resp.json().get("rows", [])]


def import_100_real_garments() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    counts = {k: 0 for k in TARGET_QUOTAS}
    total_target = sum(TARGET_QUOTAS.values())
    imported = 0
    seen_ids = set()

    datasets_to_try = [
        "benitomartin/fashion-product-images-small-384x512",
        "ashraq/fashion-product-images-small",
    ]

    active_dataset = None
    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        for ds in datasets_to_try:
            try:
                test_rows = fetch_dataset_rows(client, ds, offset=0, length=5)
                if test_rows:
                    active_dataset = ds
                    print(f"[INFO] Using Hugging Face dataset: {ds}")
                    break
            except Exception as e:
                print(f"[WARN] Dataset {ds} unavailable: {e}")

        if not active_dataset:
            print("[ERROR] Could not connect to Hugging Face datasets server.")
            db.close()
            return 0

        offset = 0
        max_offset = 6000

        while imported < total_target and offset < max_offset:
            try:
                rows = fetch_dataset_rows(client, active_dataset, offset=offset, length=100)
            except Exception as e:
                print(f"[WARN] Fetch failed at offset {offset}: {e}")
                offset += 100
                continue

            if not rows:
                break

            for row in rows:
                if imported >= total_target:
                    break

                art_type = row.get("articleType") or ""
                if art_type not in ARTICLE_MAP:
                    continue

                cat, sub_zh, mat, fit, t_min, t_max, seasons = ARTICLE_MAP[art_type]
                if counts[cat] >= TARGET_QUOTAS[cat]:
                    continue

                item_id = row.get("id")
                if item_id in seen_ids:
                    continue
                seen_ids.add(item_id)

                img_info = row.get("image")
                img_url = img_info.get("src") if isinstance(img_info, dict) else None
                if not img_url:
                    continue

                try:
                    img_resp = client.get(img_url, timeout=20.0)
                    if img_resp.status_code != 200 or len(img_resp.content) < 2000:
                        continue

                    img = Image.open(io.BytesIO(img_resp.content))
                    img = ImageOps.exif_transpose(img)
                    img.thumbnail((800, 1000), Image.Resampling.LANCZOS)

                    uid = uuid.uuid4().hex[:10]
                    orig_fname = f"real_{uid}.png"
                    cut_fname = f"real_{uid}_cut.png"
                    img.convert("RGB").save(IMAGES_DIR / "originals" / orig_fname, format="PNG", optimize=True)

                    cut_img = _run_u2netp_salient_matting(img)
                    if cut_img is None:
                        cut_img = img.convert("RGBA")
                    cut_img.save(IMAGES_DIR / "cutouts" / cut_fname, format="PNG", optimize=True)

                    colors = extract_garment_colors(cut_img, ambient_gain=1.0)
                    p_color = colors["primary_color"]
                    p_hex = colors["primary_color_hex"]
                    s_color = colors["secondary_color"]
                    c_temp = colors["color_temp"]

                    usage = row.get("usage") or "Casual"
                    style_tags, occasions = USAGE_STYLE_MAP.get(
                        usage, (["极简智性 (Clean Fit)", "日常百搭"], ["日常通勤", "周末休闲"])
                    )
                    eng_title = (row.get("productDisplayName") or "").strip()
                    zh_name = f"{p_color}{sub_zh}"
                    if eng_title:
                        brand = eng_title.split(" ")[0]
                        if len(brand) >= 2 and brand.isalpha():
                            zh_name = f"{brand} {p_color}{sub_zh}"

                    ai_desc = (
                        f"精选真实单品「{eng_title or zh_name}」，主色调为{p_color}（{c_temp}），"
                        f"{mat}材质，{fit}版型，适合{'/'.join(occasions[:2])}场景搭配。"
                    )

                    garment = Garment(
                        name=zh_name,
                        category=cat,
                        sub_category=sub_zh,
                        original_image_path=f"/images/originals/{orig_fname}",
                        cutout_image_path=f"/images/cutouts/{cut_fname}",
                        prefer_original=False,
                        primary_color=p_color,
                        primary_color_hex=p_hex,
                        secondary_color=s_color,
                        secondary_color_hex=colors.get("secondary_color_hex", ""),
                        color_temp=c_temp,
                        material=mat,
                        fit_type=fit,
                        seasons=seasons,
                        temp_min=t_min,
                        temp_max=t_max,
                        style_tags=style_tags,
                        occasions=occasions,
                        ai_description=ai_desc,
                        wear_count=0,
                        is_favorite=False,
                        is_demo=False,
                    )
                    db.add(garment)
                    db.commit()

                    counts[cat] += 1
                    imported += 1
                    if imported % 10 == 0 or imported == total_target:
                        print(f"[PROGRESS] Imported {imported}/{total_target} | Breakdown: {counts}", flush=True)
                except Exception as e:
                    continue

            offset += 100

    db.close()
    print(f"[DONE] Successfully imported {imported} real clothing items! Breakdown: {counts}")
    return imported


if __name__ == "__main__":
    try:
        from backend.auth import script_scope
    except ImportError:  # run as a module: python -m backend.xxx
        from .auth import script_scope
    with script_scope():
        n = import_100_real_garments()
    if n == 0:
        sys.exit(1)
