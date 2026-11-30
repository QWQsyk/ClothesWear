from __future__ import annotations

import io
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Tuple
import httpx
from PIL import Image, ImageOps

from .database import Base, IMAGES_DIR, SessionLocal, engine
from .models import Garment, Outfit
from .services.image_proc import _run_u2netp_salient_matting, extract_garment_colors

# Curated editorial color whitelist (Clean Fit / Quiet Luxury palette)
AESTHETIC_COLORS = {
    "Black",
    "White",
    "Off White",
    "Beige",
    "Light Beige",
    "Dark Beige",
    "Grey",
    "Dark Grey",
    "Light Grey",
    "Dark Blue",
    "Blue",
    "Light Blue",
    "Greyish Beige",
    "Yellowish Brown",
    "Light Brown",
    "Brown",
    "Dark Brown",
    "Khaki",
    "Greenish Khaki",
    "Dark Green",
}

AESTHETIC_PATTERNS = {"Solid", "Melange", "Denim", "Stripe", "Check", "Chambray"}

HM_TYPE_MAP: Dict[str, Tuple[str, str, str, str, int, int, List[str]]] = {
    # Tops
    "Sweater": ("tops", "极简针织毛衣", "羊毛羊绒混纺", "宽松", 6, 20, ["春", "秋", "冬"]),
    "Shirt": ("tops", "质感廓形衬衫", "高支纯棉/亚麻", "宽松", 14, 26, ["春", "夏", "秋"]),
    "Blouse": ("tops", "垂感气质衬衫", "醋酸/真丝混纺", "合身", 16, 27, ["春", "夏", "秋"]),
    "T-shirt": ("tops", "重磅极简T恤", "精梳纯棉", "合身", 20, 32, ["春", "夏", "秋"]),
    "Hoodie": ("tops", "重磅廓形连帽卫衣", "纯棉毛圈", "宽松", 8, 21, ["春", "秋", "冬"]),
    "Top": ("tops", "极简修身上衣", "亲肤针织棉", "修身", 16, 28, ["春", "夏", "秋"]),
    "Polo shirt": ("tops", "老钱风针织Polo衫", "精梳棉针织", "合身", 16, 27, ["春", "夏", "秋"]),
    # Outerwear
    "Blazer": ("outerwear", "精裁廓形西装外套", "精纺羊毛混纺", "宽松", 10, 22, ["春", "秋", "冬"]),
    "Coat": ("outerwear", "极简长款呢大衣/风衣", "精纺羊毛呢/防风棉", "宽松", 2, 16, ["秋", "冬"]),
    "Jacket": ("outerwear", "都市廓形短夹克", "挺括斜纹棉/尼龙", "宽松", 8, 20, ["春", "秋", "冬"]),
    "Cardigan": ("outerwear", "法式软糯针织开衫", "羊毛羊绒混纺", "合身", 12, 23, ["春", "秋"]),
    "Vest top": ("outerwear", "极简马甲背心", "精纺混纺", "合身", 12, 22, ["春", "秋"]),
    # Bottoms
    "Trousers": ("bottoms", "垂坠感高腰阔腿西装裤", "垂坠西装面料", "高腰", 10, 26, ["春", "夏", "秋", "冬"]),
    "Jeans": ("bottoms", "复古高腰直筒牛仔裤", "水洗纯棉丹宁", "高腰", 8, 26, ["春", "夏", "秋", "冬"]),
    "Skirt": ("bottoms", "极简A字半身裙", "垂坠精纺面料", "高腰", 16, 29, ["春", "夏", "秋"]),
    "Shorts": ("bottoms", "高腰百慕大短裤", "挺括纯棉斜纹", "高腰", 23, 34, ["夏"]),
    # One-piece
    "Dress": ("one_piece", "极简剪裁连衣裙", "垂坠亲肤面料", "合身", 18, 30, ["春", "夏", "秋"]),
    "Jumpsuit/Playsuit": ("one_piece", "利落廓形连体裤", "垂坠混纺面料", "高腰", 17, 28, ["春", "夏", "秋"]),
    # Shoes
    "Sneakers": ("shoes", "极简复古休闲板鞋", "头层牛皮/麂皮", "合身", 5, 30, ["春", "夏", "秋", "冬"]),
    "Boots": ("shoes", "极简哑光切尔西短靴", "头层小牛皮", "合身", 0, 19, ["春", "秋", "冬"]),
    "Flat shoe": ("shoes", "法式复古乐福鞋/单鞋", "头层小牛皮", "合身", 8, 28, ["春", "夏", "秋"]),
    "Ballerinas": ("shoes", "极简芭蕾平底单鞋", "柔软小羊皮", "合身", 14, 30, ["春", "夏", "秋"]),
    "Heeled sandals": ("shoes", "极简细带凉鞋", "软牛皮", "合身", 22, 35, ["夏"]),
    "Pumps": ("shoes", "极简尖头通勤单鞋", "小牛皮", "合身", 12, 28, ["春", "夏", "秋"]),
    # Accessories
    "Bag": ("accessories", "极简皮质单肩托特包", "头层质感牛皮", "合身", 0, 35, ["春", "夏", "秋", "冬"]),
    "Belt": ("accessories", "极简金属扣真皮腰带", "头层牛皮", "合身", 0, 35, ["春", "夏", "秋", "冬"]),
    "Scarf": ("accessories", "温暖羊毛羊绒围巾", "精纺羊毛羊绒", "合身", -5, 18, ["秋", "冬"]),
    "Cap/peaked": ("accessories", "极简水洗棒球帽", "纯棉斜纹", "合身", 5, 35, ["春", "夏", "秋", "冬"]),
    "Sunglasses": ("accessories", "极简复古墨镜", "板材镜架", "合身", 10, 38, ["春", "夏", "秋"]),
}

TARGET_HM_QUOTAS = {
    "tops": 10,
    "outerwear": 8,
    "bottoms": 8,
    "one_piece": 4,
    "shoes": 6,
    "accessories": 4,
}


def import_flagship_local_3(db) -> int:
    specs = [
        (
            "shop_top_oatmeal_knit.png",
            "COS风 燕麦米白重磅山羊绒圆领毛衣",
            "tops",
            "羊绒针织衫",
            "100% 阿拉善山羊绒",
            "合身",
            ["春", "秋", "冬"],
            6,
            20,
        ),
        (
            "shop_shoe_samba_trainer.png",
            "经典复古米白拼浅灰麂皮生胶底德训鞋",
            "shoes",
            "复古德训鞋",
            "头层小牛皮拼麂皮",
            "合身",
            ["春", "夏", "秋", "冬"],
            5,
            30,
        ),
        (
            "shop_acc_black_bag.png",
            "曜石黑极简月牙软牛皮腋下流浪包",
            "accessories",
            "月牙腋下包",
            "柔软头层粒面牛皮",
            "合身",
            ["春", "夏", "秋", "冬"],
            0,
            35,
        ),
    ]
    added = 0
    for fname, name, cat, sub, mat, fit, seasons, tmin, tmax in specs:
        orig_disk = IMAGES_DIR / "originals" / fname
        if not orig_disk.exists():
            continue
        img = Image.open(orig_disk)
        img = ImageOps.exif_transpose(img)
        img.thumbnail((900, 1200), Image.Resampling.LANCZOS)
        img.convert("RGB").save(orig_disk, format="PNG", optimize=True)

        cut_img = _run_u2netp_salient_matting(img) or img.convert("RGBA")
        cut_fname = fname.replace(".png", "_cut.png")
        cut_img.save(IMAGES_DIR / "cutouts" / cut_fname, format="PNG", optimize=True)
        colors = extract_garment_colors(cut_img, ambient_gain=1.0)

        db.add(
            Garment(
                name=name,
                category=cat,
                sub_category=sub,
                original_image_path=f"/images/originals/{fname}",
                cutout_image_path=f"/images/cutouts/{cut_fname}",
                prefer_original=False,
                primary_color=colors["primary_color"],
                primary_color_hex=colors["primary_color_hex"],
                secondary_color=colors.get("secondary_color", ""),
                secondary_color_hex=colors.get("secondary_color_hex", ""),
                color_temp=colors["color_temp"],
                material=mat,
                fit_type=fit,
                seasons=seasons,
                temp_min=tmin,
                temp_max=tmax,
                style_tags=["静奢老钱风", "极简智性 (Clean Fit)", "法式松弛感"],
                occasions=["日常通勤", "约会看展", "周末休闲"],
                ai_description=f"精品买手店级单品「{name}」，主色调为{colors['primary_color']}（{colors['color_temp']}），{mat}材质，剪裁利落百搭。",
                wear_count=0,
                is_favorite=True,
                is_demo=False,
            )
        )
        added += 1
        print(f"[FLAGSHIP] Added {name}")
    db.commit()
    return added


def import_hm_and_zara_capsule() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    # Clear old vector-drawn demo items and previous shop/hm imports
    db.query(Garment).filter(Garment.is_demo == True).delete()
    db.query(Outfit).filter(Outfit.is_demo == True).delete()
    db.query(Garment).filter(
        Garment.original_image_path.like("/images/originals/shop_%")
    ).delete(synchronize_session=False)
    db.query(Garment).filter(
        Garment.original_image_path.like("/images/originals/hm_%")
    ).delete(synchronize_session=False)
    db.query(Garment).filter(
        Garment.original_image_path.like("/images/originals/zara_%")
    ).delete(synchronize_session=False)
    db.commit()

    total_added = import_flagship_local_3(db)

    with httpx.Client(follow_redirects=True, timeout=25.0) as client:
        # 1. Import 6 genuine ZARA official flat-lay shirts/tops from hrsvrn/fashion-zara
        try:
            zr = client.get(
                "https://datasets-server.huggingface.co/rows",
                params={
                    "dataset": "hrsvrn/fashion-zara",
                    "config": "default",
                    "split": "train",
                    "offset": 0,
                    "length": 6,
                },
            )
            if zr.status_code == 200:
                for i, r in enumerate(zr.json().get("rows", [])):
                    src = r.get("row", {}).get("image", {}).get("src")
                    if not src:
                        continue
                    img_bytes = client.get(src).content
                    if len(img_bytes) < 2000:
                        continue
                    img = Image.open(io.BytesIO(img_bytes))
                    img = ImageOps.exif_transpose(img)
                    uid = uuid.uuid4().hex[:8]
                    orig_f = f"zara_{uid}.png"
                    cut_f = f"zara_{uid}_cut.png"
                    img.convert("RGB").save(IMAGES_DIR / "originals" / orig_f, format="PNG")
                    cut_img = _run_u2netp_salient_matting(img) or img.convert("RGBA")
                    cut_img.save(IMAGES_DIR / "cutouts" / cut_f, format="PNG")
                    colors = extract_garment_colors(cut_img, ambient_gain=1.0)
                    db.add(
                        Garment(
                            name=f"ZARA {colors['primary_color']}廓形极简衬衫",
                            category="tops",
                            sub_category="极简衬衫",
                            original_image_path=f"/images/originals/{orig_f}",
                            cutout_image_path=f"/images/cutouts/{cut_f}",
                            prefer_original=False,
                            primary_color=colors["primary_color"],
                            primary_color_hex=colors["primary_color_hex"],
                            secondary_color=colors.get("secondary_color", ""),
                            color_temp=colors["color_temp"],
                            material="高支纯棉/亚麻混纺",
                            fit_type="宽松",
                            seasons=["春", "夏", "秋"],
                            temp_min=16,
                            temp_max=28,
                            style_tags=["极简智性 (Clean Fit)", "法式松弛感", "ZARA 同款"],
                            occasions=["日常通勤", "周末休闲", "约会看展"],
                            ai_description=f"ZARA 官方平铺白底单品，{colors['primary_color']}基调，版型宽松利落，极具都市松弛感。",
                            wear_count=0,
                            is_favorite=(i == 1),
                            is_demo=False,
                        )
                    )
                    db.commit()
                    total_added += 1
                    print(f"[ZARA] Added #{i+1} {colors['primary_color']}衬衫")
        except Exception as e:
            print(f"[WARN] ZARA fetch skipped: {e}")

        # 2. Import 40 curated minimalist H&M official studio single-item garments
        counts = {k: 0 for k in TARGET_HM_QUOTAS}
        target_hm_total = sum(TARGET_HM_QUOTAS.values())
        hm_added = 0
        seen_codes = set()
        offset = 0

        while hm_added < target_hm_total and offset < 5000:
            try:
                resp = client.get(
                    "https://datasets-server.huggingface.co/rows",
                    params={
                        "dataset": "Qdrant/hm_ecommerce_products",
                        "config": "default",
                        "split": "train",
                        "offset": offset,
                        "length": 100,
                    },
                )
                if resp.status_code != 200:
                    offset += 100
                    continue
                rows = [r.get("row", {}) for r in resp.json().get("rows", [])]
            except Exception as e:
                print(f"[WARN] HM batch {offset} failed: {e}")
                offset += 100
                continue

            if not rows:
                break

            for row in rows:
                if hm_added >= target_hm_total:
                    break
                idx_group = row.get("index_group_name") or ""
                if idx_group not in ("Ladieswear", "Menswear", "Divided"):
                    continue
                p_type = row.get("product_type_name") or ""
                if p_type not in HM_TYPE_MAP:
                    continue
                cat, sub_zh, mat, fit, t_min, t_max, seasons = HM_TYPE_MAP[p_type]
                if counts[cat] >= TARGET_HM_QUOTAS[cat]:
                    continue

                pattern = row.get("graphical_appearance_name") or ""
                if pattern not in AESTHETIC_PATTERNS:
                    continue
                col_name = row.get("colour_group_name") or ""
                if col_name not in AESTHETIC_COLORS:
                    continue

                p_code = row.get("product_code")
                if p_code in seen_codes:
                    continue
                seen_codes.add(p_code)

                img_url = row.get("image_url")
                if not img_url or not str(img_url).startswith("http"):
                    continue

                try:
                    ir = client.get(img_url, timeout=15.0)
                    if ir.status_code != 200 or len(ir.content) < 3000:
                        continue
                    img = Image.open(io.BytesIO(ir.content))
                    img = ImageOps.exif_transpose(img)
                    img.thumbnail((800, 1000), Image.Resampling.LANCZOS)

                    uid = uuid.uuid4().hex[:8]
                    orig_f = f"hm_{uid}.png"
                    cut_f = f"hm_{uid}_cut.png"
                    img.convert("RGB").save(IMAGES_DIR / "originals" / orig_f, format="PNG")

                    cut_img = _run_u2netp_salient_matting(img) or img.convert("RGBA")
                    cut_img.save(IMAGES_DIR / "cutouts" / cut_f, format="PNG")
                    colors = extract_garment_colors(cut_img, ambient_gain=1.0)

                    eng_name = (row.get("prod_name") or "").strip()
                    desc_en = (row.get("detail_desc") or "").strip()
                    zh_name = f"H&M 极简{colors['primary_color']}{sub_zh}"

                    db.add(
                        Garment(
                            name=zh_name,
                            category=cat,
                            sub_category=sub_zh,
                            original_image_path=f"/images/originals/{orig_f}",
                            cutout_image_path=f"/images/cutouts/{cut_f}",
                            prefer_original=False,
                            primary_color=colors["primary_color"],
                            primary_color_hex=colors["primary_color_hex"],
                            secondary_color=colors.get("secondary_color", ""),
                            color_temp=colors["color_temp"],
                            material=mat,
                            fit_type=fit,
                            seasons=seasons,
                            temp_min=t_min,
                            temp_max=t_max,
                            style_tags=["北欧极简", "Clean Fit", "日常百搭"],
                            occasions=["日常通勤", "周末休闲", "约会看展"],
                            ai_description=f"北欧极简官方单品「{eng_name}」，纯色高级质感（{colors['primary_color']}·{colors['color_temp']}），{mat}，{fit}版型。{desc_en[:60]}",
                            wear_count=0,
                            is_favorite=False,
                            is_demo=False,
                        )
                    )
                    db.commit()
                    counts[cat] += 1
                    hm_added += 1
                    total_added += 1
                    if hm_added % 5 == 0 or hm_added == target_hm_total:
                        print(f"[HM] Imported {hm_added}/{target_hm_total} | {counts}", flush=True)
                except Exception:
                    continue

            offset += 100

    db.close()
    print(f"[DONE] Total high-aesthetic single-item studio garments imported: {total_added}")
    return total_added


if __name__ == "__main__":
    try:
        from backend.auth import script_scope
    except ImportError:  # run as a module: python -m backend.xxx
        from .auth import script_scope
    with script_scope():
        n = import_hm_and_zara_capsule()
    if n == 0:
        sys.exit(1)
