from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List
from PIL import Image, ImageOps

from .database import Base, IMAGES_DIR, SessionLocal, engine
from .models import Garment, Outfit
from .services.image_proc import _run_u2netp_salient_matting, extract_garment_colors

BOUTIQUE_CATALOG: List[Dict[str, Any]] = [
    # Tops (5)
    {
        "file": "shop_top_oatmeal_knit.png",
        "name": "COS风 燕麦米白重磅山羊绒圆领毛衣",
        "category": "tops",
        "sub_category": "羊绒针织衫",
        "material": "100% 阿拉善山羊绒",
        "fit_type": "合身",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 6,
        "temp_max": 20,
        "style_tags": ["静奢老钱风", "极简智性 (Clean Fit)", "法式松弛感"],
        "occasions": ["日常通勤", "约会看展", "周末休闲"],
        "ai_description": "温润燕麦米白色重磅圆领山羊绒毛衣，细密肌理感高级耐看，单穿或作为风衣、西装内搭都极显松弛贵气。",
    },
    {
        "file": "shop_top_blue_shirt.png",
        "name": "雾霾浅蓝细条纹廓形牛津纺长袖衬衫",
        "category": "tops",
        "sub_category": "条纹衬衫",
        "material": "高支精梳纯棉牛津纺",
        "fit_type": "宽松",
        "seasons": ["春", "夏", "秋"],
        "temp_min": 14,
        "temp_max": 26,
        "style_tags": ["极简智性 (Clean Fit)", "都市雅痞通勤", "知识分子风"],
        "occasions": ["日常通勤", "重要会议", "周末休闲"],
        "ai_description": "经典蓝白细竖条纹落肩廓形衬衫，面料挺括有骨感，解开领口两颗扣子极显颈部线条与清爽少年感。",
    },
    {
        "file": "shop_top_black_turtleneck.png",
        "name": "曜石黑修身坑条半高领精纺打底针织衫",
        "category": "tops",
        "sub_category": "半高领打底衫",
        "material": "澳洲美利奴精纺羊毛",
        "fit_type": "修身",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 5,
        "temp_max": 19,
        "style_tags": ["极简智性 (Clean Fit)", "静奢老钱风", "高智感"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "极致显瘦的修身纵向坑条半高领打底，作为西装、皮夹克或风衣的内搭能够稳稳收紧视觉中心，拉长比例。",
    },
    {
        "file": "shop_top_cream_hoodie.png",
        "name": "奶油杏色 Clean Fit 重磅立体连帽卫衣",
        "category": "tops",
        "sub_category": "重磅连帽卫衣",
        "material": "460g 重磅纯棉毛圈",
        "fit_type": "宽松",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 8,
        "temp_max": 21,
        "style_tags": ["极简智性 (Clean Fit)", "日系 CityBoy/Girl", "松弛感"],
        "occasions": ["周末休闲", "日常通勤", "户外旅行"],
        "ai_description": "双层挺括不塌陷的立体帽型设计，奶油杏色温柔提亮肤色，搭配牛仔裤、卡其阔腿裤或叠穿风衣都极具街头画报感。",
    },
    {
        "file": "shop_top_white_tee.png",
        "name": "云朵纯白 320g 重磅落肩极简圆领T恤",
        "category": "tops",
        "sub_category": "重磅纯棉T恤",
        "material": "320g 精梳新疆长绒棉",
        "fit_type": "宽松",
        "seasons": ["春", "夏", "秋"],
        "temp_min": 18,
        "temp_max": 33,
        "style_tags": ["极简智性 (Clean Fit)", "日常百搭", "日系简约"],
        "occasions": ["周末休闲", "日常通勤", "户外旅行"],
        "ai_description": "衣橱最高频的基础白T，高克重不透肉、小领口不易变形，是所有外套与牛仔裤的万能清爽打底。",
    },
    # Outerwear (4)
    {
        "file": "shop_outer_khaki_trench.png",
        "name": "经典卡其双排扣廓形长款战壕风衣",
        "category": "outerwear",
        "sub_category": "长款风衣",
        "material": "高密防风嘎巴甸斜纹棉",
        "fit_type": "宽松",
        "seasons": ["春", "秋"],
        "temp_min": 9,
        "temp_max": 21,
        "style_tags": ["法式松弛感", "英伦经典", "都市雅痞通勤"],
        "occasions": ["日常通勤", "约会看展", "户外旅行"],
        "ai_description": "大气及膝廓形长风衣配玳瑁双排扣与腰带，敞穿走路带风、系带勾勒高腰线，春秋温差叠穿核心单品。",
    },
    {
        "file": "shop_outer_charcoal_blazer.png",
        "name": "深炭灰精纺羊毛微垫肩廓形西装外套",
        "category": "outerwear",
        "sub_category": "西装外套",
        "material": "意大利精纺全羊毛",
        "fit_type": "宽松",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 10,
        "temp_max": 22,
        "style_tags": ["极简智性 (Clean Fit)", "知识分子风", "都市雅痞通勤"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "利落微垫肩落肩廓形，深炭灰比纯黑更具高级呼吸感，配牛仔裤混搭松弛时髦，配西装裤气场全开。",
    },
    {
        "file": "shop_outer_denim_jacket.png",
        "name": "复古水洗靛蓝赤耳丹宁短款牛仔夹克",
        "category": "outerwear",
        "sub_category": "牛仔夹克",
        "material": "14oz 复古水洗赤耳丹宁",
        "fit_type": "短款",
        "seasons": ["春", "秋"],
        "temp_min": 12,
        "temp_max": 23,
        "style_tags": ["温暖复古质感", "日系 CityBoy/Girl", "Clean Fit"],
        "occasions": ["周末休闲", "户外旅行", "约会看展"],
        "ai_description": "短款 Boxy 剪裁天然打造「上短下长」三七分黄金比例，复古水洗色调与卡其裤、白T或黑色西装裤绝配。",
    },
    {
        "file": "shop_outer_suede_jacket.png",
        "name": "Lemaire风 摩卡深棕麂皮翻领拉链短夹克",
        "category": "outerwear",
        "sub_category": "麂皮飞行员夹克",
        "material": "头层绵羊反绒麂皮",
        "fit_type": "短款",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 8,
        "temp_max": 20,
        "style_tags": ["静奢老钱风", "温暖复古质感", "法式松弛感"],
        "occasions": ["约会看展", "日常通勤", "周末休闲"],
        "ai_description": "浓郁摩卡深棕麂皮绒面配哑光银色拉链，秋冬质感拉满，与燕麦色针织和蓝色牛仔裤碰撞出电影画报感。",
    },
    # Bottoms (4)
    {
        "file": "shop_bottom_vintage_jeans.png",
        "name": "复古水洗中蓝高腰直筒阔腿牛仔裤",
        "category": "bottoms",
        "sub_category": "直筒阔腿牛仔裤",
        "material": "13oz 纯棉水洗丹宁",
        "fit_type": "高腰",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 6,
        "temp_max": 27,
        "style_tags": ["极简智性 (Clean Fit)", "法式松弛感", "日常百搭"],
        "occasions": ["日常通勤", "周末休闲", "户外旅行"],
        "ai_description": "Clean Fit 灵魂神裤，恰到好处的中度复古水洗蓝，高腰直筒微阔裤管修饰各种腿型，四季百搭。",
    },
    {
        "file": "shop_bottom_oatmeal_trousers.png",
        "name": "燕麦暖灰双褶垂坠感高腰阔腿西装裤",
        "category": "bottoms",
        "sub_category": "阔腿西装裤",
        "material": "醋酸羊毛混纺西装料",
        "fit_type": "高腰",
        "seasons": ["春", "夏", "秋"],
        "temp_min": 12,
        "temp_max": 26,
        "style_tags": ["静奢老钱风", "极简智性 (Clean Fit)", "法式松弛感"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "裤头立体双褶与极佳垂坠感，与米白、卡其、摩卡色构成高级大地色系渐层（Tone-on-Tone）。",
    },
    {
        "file": "shop_bottom_black_trousers.png",
        "name": "曜石黑精裁垂感直筒西装长裤",
        "category": "bottoms",
        "sub_category": "直筒西装裤",
        "material": "高支精纺抗皱羊毛混纺",
        "fit_type": "高腰",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 6,
        "temp_max": 26,
        "style_tags": ["极简智性 (Clean Fit)", "都市雅痞通勤", "高智感"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "笔挺裤线自带纵向拉伸视觉效果，显瘦显腿长，上身无论搭卫衣、衬衫还是西装都利落高级。",
    },
    {
        "file": "shop_bottom_khaki_chinos.png",
        "name": "日系经典卡其阔腿工装休闲长裤",
        "category": "bottoms",
        "sub_category": "卡其阔腿休闲裤",
        "material": "高密水洗斜纹纯棉",
        "fit_type": "宽松",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 8,
        "temp_max": 27,
        "style_tags": ["日系 CityBoy/Girl", "温暖复古质感", "松弛感"],
        "occasions": ["周末休闲", "日常通勤", "户外旅行"],
        "ai_description": "日系松弛感代表单品，挺括斜纹棉撑起利落裤型，搭配浅蓝条纹衬衫、牛仔夹克或德训鞋都毫不费力。",
    },
    # Shoes (4)
    {
        "file": "shop_shoe_samba_trainer.png",
        "name": "经典复古米白拼浅灰麂皮生胶底德训鞋",
        "category": "shoes",
        "sub_category": "复古德训鞋",
        "material": "头层小牛皮拼接浅灰麂皮",
        "fit_type": "合身",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 5,
        "temp_max": 30,
        "style_tags": ["极简智性 (Clean Fit)", "法式松弛感", "日常百搭"],
        "occasions": ["日常通勤", "周末休闲", "户外旅行"],
        "ai_description": "鞋型修长不笨重，生胶大底自带复古滤镜，搭配阔腿西装裤、牛仔裤和风衣都能轻松拿捏松弛时髦感。",
    },
    {
        "file": "shop_shoe_retro_runner.png",
        "name": "复古银灰拼奶油白网面慢跑老爹鞋",
        "category": "shoes",
        "sub_category": "复古慢跑鞋",
        "material": "透气银灰网面拼合成革",
        "fit_type": "合身",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 5,
        "temp_max": 30,
        "style_tags": ["日系 CityBoy/Girl", "运动松弛", "Clean Fit"],
        "occasions": ["周末休闲", "户外旅行", "日常通勤"],
        "ai_description": "脚感轻盈舒适且自带微增高效果，银灰金属感点亮深色下装，是卫衣、卡其裤与休闲西装的绝佳混搭利器。",
    },
    {
        "file": "shop_shoe_brown_loafers.png",
        "name": "摩卡深棕抛光小牛皮复古乐福鞋",
        "category": "shoes",
        "sub_category": "复古乐福鞋",
        "material": "意大利抛光头层小牛皮",
        "fit_type": "合身",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 5,
        "temp_max": 28,
        "style_tags": ["静奢老钱风", "知识分子风", "都市雅痞通勤"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "温润深棕皮质泛着细腻光泽，可与焦糖托特包、摩卡麂皮夹克或卡其风衣形成高级的鞋包色彩呼应。",
    },
    {
        "file": "shop_shoe_black_boots.png",
        "name": "曜石黑哑光牛皮厚底极简切尔西短靴",
        "category": "shoes",
        "sub_category": "切尔西短靴",
        "material": "头层哑光小牛皮",
        "fit_type": "合身",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 0,
        "temp_max": 20,
        "style_tags": ["极简智性 (Clean Fit)", "酷感极简", "都市雅痞通勤"],
        "occasions": ["日常通勤", "约会看展", "重要会议"],
        "ai_description": "利落收踝靴筒配微厚鞋底，瞬间拉长腿部线条，秋冬搭配大衣、西装裤或直筒牛仔裤气场十足。",
    },
    # Accessories (3)
    {
        "file": "shop_acc_caramel_tote.png",
        "name": "焦糖棕植鞣光面牛皮极简大号托特包",
        "category": "accessories",
        "sub_category": "单肩托特包",
        "material": "头层植鞣光面牛皮",
        "fit_type": "合身",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 0,
        "temp_max": 35,
        "style_tags": ["静奢老钱风", "法式松弛感", "都市雅痞通勤"],
        "occasions": ["日常通勤", "约会看展", "重要会议"],
        "ai_description": "极简建筑感轮廓配克制暖金扣件，作为全身造型的暖调视觉锚点，轻松装下通勤物品同时提升高级感。",
    },
    {
        "file": "shop_acc_black_bag.png",
        "name": "曜石黑极简月牙软牛皮腋下流浪包",
        "category": "accessories",
        "sub_category": "月牙腋下包",
        "material": "柔软头层粒面牛皮",
        "fit_type": "合身",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 0,
        "temp_max": 35,
        "style_tags": ["极简智性 (Clean Fit)", "法式松弛感", "高智感"],
        "occasions": ["约会看展", "周末休闲", "日常通勤"],
        "ai_description": "随性优雅的极简月牙包型，贴合身侧不累赘，为日常极简穿搭增添恰到好处的精致廓形点缀。",
    },
    {
        "file": "shop_acc_oatmeal_scarf.png",
        "name": "燕麦暖白羊绒流苏秋冬围巾",
        "category": "accessories",
        "sub_category": "羊绒围巾",
        "material": "100% 软糯山羊绒",
        "fit_type": "合身",
        "seasons": ["秋", "冬"],
        "temp_min": -5,
        "temp_max": 16,
        "style_tags": ["静奢老钱风", "温暖复古质感", "法式松弛感"],
        "occasions": ["日常通勤", "约会看展", "户外旅行"],
        "ai_description": "轻盈蓬松的燕麦色羊绒围巾，秋冬搭在深炭灰西装或卡其风衣领口，瞬间柔化面部线条并增加温暖层次感。",
    },
]


def import_boutique_wardrobe() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    # Clear old demo vector drawings so the gallery showcases pure photorealistic single-item garments
    db.query(Garment).filter(Garment.is_demo == True).delete()
    db.query(Outfit).filter(Outfit.is_demo == True).delete()
    # Also remove any previous boutique import duplicates
    db.query(Garment).filter(
        Garment.original_image_path.like("/images/originals/shop_%")
    ).delete(synchronize_session=False)
    db.commit()

    count = 0
    for spec in BOUTIQUE_CATALOG:
        orig_disk = IMAGES_DIR / "originals" / spec["file"]
        if not orig_disk.exists():
            print(f"[SKIP] Missing {orig_disk}")
            continue

        img = Image.open(orig_disk)
        img = ImageOps.exif_transpose(img)
        img.thumbnail((900, 1200), Image.Resampling.LANCZOS)
        img.convert("RGB").save(orig_disk, format="PNG", optimize=True)

        cut_img = _run_u2netp_salient_matting(img)
        if cut_img is None:
            cut_img = img.convert("RGBA")

        cut_fname = spec["file"].replace(".png", "_cut.png")
        cut_disk = IMAGES_DIR / "cutouts" / cut_fname
        cut_img.save(cut_disk, format="PNG", optimize=True)

        colors = extract_garment_colors(cut_img, ambient_gain=1.0)

        g = Garment(
            name=spec["name"],
            category=spec["category"],
            sub_category=spec["sub_category"],
            original_image_path=f"/images/originals/{spec['file']}",
            cutout_image_path=f"/images/cutouts/{cut_fname}",
            prefer_original=False,
            primary_color=colors["primary_color"],
            primary_color_hex=colors["primary_color_hex"],
            secondary_color=colors.get("secondary_color", ""),
            secondary_color_hex=colors.get("secondary_color_hex", ""),
            color_temp=colors["color_temp"],
            material=spec["material"],
            fit_type=spec["fit_type"],
            seasons=spec["seasons"],
            temp_min=spec["temp_min"],
            temp_max=spec["temp_max"],
            style_tags=spec["style_tags"],
            occasions=spec["occasions"],
            ai_description=spec["ai_description"],
            wear_count=0,
            is_favorite=count in (0, 5, 6, 9, 13, 17),
            is_demo=False,
        )
        db.add(g)
        count += 1
        print(
            f"[OK] {count:2d}. {spec['name']} | {colors['primary_color']} {colors['primary_color_hex']}"
        )

    db.commit()
    db.close()
    print(f"[DONE] Imported {count} high-aesthetic studio single-item garments!")
    return count


if __name__ == "__main__":
    try:
        from backend.auth import script_scope
    except ImportError:  # run as a module: python -m backend.xxx
        from .auth import script_scope
    with script_scope():
        import_boutique_wardrobe()
