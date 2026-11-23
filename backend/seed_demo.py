from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Tuple
from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy.orm import Session

from .database import IMAGES_DIR
from .models import AISettings, CalendarLog, Garment, Outfit, UserProfile
from .services.ai_engine import build_lookbook_canvas_layout


def _draw_garment_illustration(
    kind: str,
    fill_rgb: Tuple[int, int, int],
    accent_rgb: Tuple[int, int, int],
) -> Tuple[Image.Image, Image.Image]:
    """
    Render a high-resolution (600x720) vector-like garment silhouette with realistic
    shading, seams, collars, and buttons:
    - Returns (original_with_warm_backdrop, transparent_cutout_rgba)
    """
    w, h = 600, 720
    cutout = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(cutout)

    darker = tuple(max(0, c - 28) for c in fill_rgb)
    lighter = tuple(min(255, c + 18) for c in fill_rgb)
    outline = (*darker, 255)
    body_fill = (*fill_rgb, 255)
    accent_fill = (*accent_rgb, 255)

    if kind == "knit_sweater":
        # High-neck cashmere sweater
        # Left & right sleeves
        draw.polygon([(170, 145), (75, 420), (140, 445), (205, 240)], fill=body_fill, outline=outline)
        draw.polygon([(430, 145), (525, 420), (460, 445), (395, 240)], fill=body_fill, outline=outline)
        # Torso
        draw.rounded_rectangle([170, 135, 430, 560], radius=24, fill=body_fill, outline=outline, width=3)
        # Ribbed hem & collar
        draw.rounded_rectangle([240, 95, 360, 150], radius=12, fill=accent_fill, outline=outline, width=3)
        draw.rectangle([175, 520, 425, 560], fill=accent_fill, outline=outline, width=2)
        # Subtle vertical knit cable texture lines
        for x in range(210, 400, 32):
            draw.line([(x, 155), (x, 515)], fill=(*darker, 90), width=2)

    elif kind == "oxford_shirt":
        # Relaxed striped Oxford shirt
        draw.polygon([(165, 150), (65, 430), (135, 455), (205, 250)], fill=body_fill, outline=outline)
        draw.polygon([(435, 150), (535, 430), (465, 455), (395, 250)], fill=body_fill, outline=outline)
        draw.rounded_rectangle([165, 140, 435, 575], radius=28, fill=body_fill, outline=outline, width=3)
        # Fine vertical stripes
        for x in range(180, 425, 16):
            draw.line([(x, 148), (x, 568)], fill=(*accent_rgb, 130), width=2)
        # Collar & placket
        draw.polygon([(235, 115), (300, 175), (260, 195), (215, 145)], fill=(250, 250, 252, 255), outline=outline)
        draw.polygon([(365, 115), (300, 175), (340, 195), (385, 145)], fill=(250, 250, 252, 255), outline=outline)
        draw.rectangle([292, 175, 308, 570], fill=(*lighter, 255), outline=outline, width=1)

    elif kind == "trench_coat":
        # Classic double-breasted long trench coat
        draw.polygon([(155, 125), (55, 460), (125, 480), (195, 240)], fill=body_fill, outline=outline)
        draw.polygon([(445, 125), (545, 460), (475, 480), (405, 240)], fill=body_fill, outline=outline)
        draw.polygon([(160, 120), (440, 120), (470, 640), (130, 640)], fill=body_fill, outline=outline)
        # Lapels
        draw.polygon([(220, 105), (300, 245), (210, 235), (185, 135)], fill=accent_fill, outline=outline)
        draw.polygon([(380, 105), (300, 245), (390, 235), (415, 135)], fill=accent_fill, outline=outline)
        # Waist belt
        draw.rounded_rectangle([148, 360, 452, 392], radius=8, fill=accent_fill, outline=outline, width=2)
        # Double-breasted buttons
        for y in (270, 325, 430):
            draw.ellipse([255, y, 273, y + 18], fill=(70, 52, 38, 255))
            draw.ellipse([327, y, 345, y + 18], fill=(70, 52, 38, 255))

    elif kind == "wool_blazer":
        # Structured oversized wool blazer
        draw.polygon([(150, 135), (65, 465), (135, 480), (195, 250)], fill=body_fill, outline=outline)
        draw.polygon([(450, 135), (535, 465), (465, 480), (405, 250)], fill=body_fill, outline=outline)
        draw.rounded_rectangle([155, 125, 445, 585], radius=18, fill=body_fill, outline=outline, width=3)
        # Deep V lapel opening
        draw.polygon([(245, 125), (300, 340), (355, 125)], fill=(238, 234, 226, 255), outline=outline)
        draw.line([(230, 125), (300, 340), (370, 125)], fill=outline, width=4)
        # Single horn button & pocket flaps
        draw.ellipse([291, 365, 309, 383], fill=(25, 25, 28, 255))
        draw.rectangle([185, 435, 255, 455], fill=accent_fill, outline=outline, width=2)
        draw.rectangle([345, 435, 415, 455], fill=accent_fill, outline=outline, width=2)

    elif kind == "straight_jeans":
        # High-waisted straight vintage denim trousers
        draw.polygon(
            [(185, 95), (415, 95), (440, 645), (320, 645), (300, 265), (280, 645), (160, 645)],
            fill=body_fill,
            outline=outline,
        )
        # Waistband & fly seam
        draw.rectangle([185, 95, 415, 132], fill=accent_fill, outline=outline, width=3)
        draw.line([(300, 132), (300, 255)], fill=outline, width=3)
        draw.ellipse([293, 106, 307, 120], fill=(195, 162, 110, 255))
        # Subtle whisker fade lines
        draw.arc([190, 135, 275, 195], start=0, end=160, fill=outline, width=3)
        draw.arc([325, 135, 410, 195], start=20, end=180, fill=outline, width=3)

    elif kind == "wide_trousers":
        # Draped pleated wide-leg tailored trousers
        draw.polygon(
            [(190, 95), (410, 95), (465, 650), (315, 650), (300, 255), (285, 650), (135, 650)],
            fill=body_fill,
            outline=outline,
        )
        draw.rectangle([190, 95, 410, 130], fill=accent_fill, outline=outline, width=2)
        # Center press pleats
        draw.line([(235, 135), (215, 640)], fill=(*darker, 140), width=2)
        draw.line([(365, 135), (385, 640)], fill=(*darker, 140), width=2)

    elif kind == "midi_dress":
        # Minimalist A-line silk slip midi dress
        draw.line([(235, 105), (235, 175)], fill=outline, width=5)
        draw.line([(365, 105), (365, 175)], fill=outline, width=5)
        draw.polygon(
            [(220, 170), (380, 170), (455, 640), (145, 640)],
            fill=body_fill,
            outline=outline,
        )
        draw.arc([220, 145, 380, 205], start=0, end=180, fill=outline, width=3)

    elif kind == "loafers":
        # Classic horsebit leather loafers (pair)
        # Left shoe
        draw.rounded_rectangle([135, 220, 285, 535], radius=62, fill=body_fill, outline=outline, width=4)
        draw.rounded_rectangle([158, 300, 262, 495], radius=40, fill=accent_fill, outline=outline, width=2)
        draw.line([(165, 315), (255, 315)], fill=(212, 175, 105, 255), width=6)
        # Right shoe
        draw.rounded_rectangle([315, 220, 465, 535], radius=62, fill=body_fill, outline=outline, width=4)
        draw.rounded_rectangle([338, 300, 442, 495], radius=40, fill=accent_fill, outline=outline, width=2)
        draw.line([(345, 315), (435, 315)], fill=(212, 175, 105, 255), width=6)

    elif kind == "leather_tote":
        # Minimalist structured leather shoulder tote bag
        draw.arc([215, 115, 385, 330], start=180, end=360, fill=outline, width=14)
        draw.polygon(
            [(145, 255), (455, 255), (425, 565), (175, 565)],
            fill=body_fill,
            outline=outline,
        )
        draw.rectangle([275, 255, 325, 315], fill=accent_fill, outline=outline, width=2)
        draw.ellipse([292, 290, 308, 306], fill=(215, 180, 110, 255))

    # Add soft drop shadow on original studio backdrop version
    studio = Image.new("RGBA", (w, h), (242, 238, 230, 255))
    s_draw = ImageDraw.Draw(studio)
    # Warm editorial wall & floor line
    s_draw.rectangle([0, 590, w, h], fill=(231, 225, 214, 255))
    s_draw.line([(0, 590), (w, 590)], fill=(216, 209, 196, 255), width=2)

    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    alpha = cutout.split()[3]
    shadow.putalpha(alpha)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
    studio.alpha_composite(cutout, (0, 0))

    return studio.convert("RGB"), cutout


DEMO_GARMENTS_SPEC = [
    {
        "slug": "demo_cashmere_knit",
        "kind": "knit_sweater",
        "fill": (242, 236, 224),
        "accent": (230, 222, 206),
        "name": "燕麦米白山羊绒高领针织衫",
        "category": "tops",
        "sub_category": "羊绒针织衫",
        "primary_color": "燕麦米白",
        "primary_color_hex": "#F2ECE0",
        "secondary_color": "奶油杏色",
        "color_temp": "暖调",
        "material": "100% 阿拉善山羊绒",
        "fit_type": "合身",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 8,
        "temp_max": 21,
        "style_tags": ["静奢老钱风", "极简智性 (Clean Fit)", "温柔松弛"],
        "occasions": ["日常通勤", "约会看展", "周末休闲"],
        "ai_description": "温润细腻的燕麦色半高领羊绒衫，纵向肌理修饰颈部线条，既可单穿展现松弛感，也是风衣与西装的绝佳内搭。",
    },
    {
        "slug": "demo_oxford_shirt",
        "kind": "oxford_shirt",
        "fill": (206, 221, 236),
        "accent": (245, 248, 252),
        "name": "雾霾浅蓝细条纹牛津纺衬衫",
        "category": "tops",
        "sub_category": "条纹衬衫",
        "primary_color": "雾霾浅蓝",
        "primary_color_hex": "#CEDDEC",
        "secondary_color": "云朵纯白",
        "color_temp": "冷调",
        "material": "高支精梳牛津纺纯棉",
        "fit_type": "宽松",
        "seasons": ["春", "夏", "秋"],
        "temp_min": 14,
        "temp_max": 26,
        "style_tags": ["极简智性 (Clean Fit)", "都市雅痞通勤", "清爽少年感"],
        "occasions": ["日常通勤", "重要会议", "周末休闲"],
        "ai_description": "经典蓝白细条纹宽松落肩衬衫，面料挺括有骨感，搭配冷调丹宁或暖调卡其都能碰撞出干净的智性气质。",
    },
    {
        "slug": "demo_trench_coat",
        "kind": "trench_coat",
        "fill": (197, 176, 149),
        "accent": (182, 158, 128),
        "name": "经典卡其双排扣廓形长风衣",
        "category": "outerwear",
        "sub_category": "长款风衣",
        "primary_color": "经典卡其",
        "primary_color_hex": "#C5B095",
        "secondary_color": "摩卡深棕",
        "color_temp": "暖调",
        "material": "高密防风嘎巴甸斜纹棉",
        "fit_type": "宽松",
        "seasons": ["春", "秋"],
        "temp_min": 10,
        "temp_max": 22,
        "style_tags": ["法式松弛感", "英伦经典", "都市雅痞通勤"],
        "occasions": ["日常通勤", "约会看展", "户外旅行"],
        "ai_description": "及膝长度的双排扣战壕风衣，自带腰带可自由调节腰线，在早晚温差较大的春秋季节极具画报氛围感。",
    },
    {
        "slug": "demo_wool_blazer",
        "kind": "wool_blazer",
        "fill": (62, 64, 68),
        "accent": (48, 50, 54),
        "name": "深炭灰精纺羊毛廓形西装外套",
        "category": "outerwear",
        "sub_category": "西装外套",
        "primary_color": "深炭灰",
        "primary_color_hex": "#3E4044",
        "secondary_color": "曜石黑",
        "color_temp": "中性",
        "material": "意大利精纺全羊毛",
        "fit_type": "宽松",
        "seasons": ["春", "秋", "冬"],
        "temp_min": 10,
        "temp_max": 23,
        "style_tags": ["极简智性 (Clean Fit)", "知识分子风", "都市雅痞通勤"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "微垫肩落肩廓形设计，有效修饰肩颈比例，深炭灰比纯黑更具高级呼吸感，可正式可休闲。",
    },
    {
        "slug": "demo_straight_jeans",
        "kind": "straight_jeans",
        "fill": (86, 116, 146),
        "accent": (72, 98, 126),
        "name": "复古水洗丹宁高腰直筒牛仔裤",
        "category": "bottoms",
        "sub_category": "直筒牛仔裤",
        "primary_color": "复古丹宁蓝",
        "primary_color_hex": "#567492",
        "secondary_color": "",
        "color_temp": "冷调",
        "material": "13oz 赤耳丹宁棉",
        "fit_type": "高腰",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 8,
        "temp_max": 27,
        "style_tags": ["法式松弛感", "温暖复古质感", "日常百搭"],
        "occasions": ["日常通勤", "周末休闲", "户外旅行"],
        "ai_description": "恰到好处的中度复古水洗蓝，高腰直筒裤管能够完美隐藏腿部线条瑕疵，拉长下半身比例。",
    },
    {
        "slug": "demo_oatmeal_trousers",
        "kind": "wide_trousers",
        "fill": (218, 210, 196),
        "accent": (205, 196, 180),
        "name": "燕麦暖灰双褶垂坠感阔腿西装裤",
        "category": "bottoms",
        "sub_category": "阔腿西装裤",
        "primary_color": "奶油杏色",
        "primary_color_hex": "#DAD2C4",
        "secondary_color": "",
        "color_temp": "暖调",
        "material": "醋酸羊毛混纺西装料",
        "fit_type": "高腰",
        "seasons": ["春", "夏", "秋"],
        "temp_min": 12,
        "temp_max": 26,
        "style_tags": ["静奢老钱风", "极简智性 (Clean Fit)", "法式松弛感"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "裤头双褶设计配合极佳的面料垂坠度，走路自带微风感，与米白、驼色或深灰上衣都能无缝衔接。",
    },
    {
        "slug": "demo_slip_dress",
        "kind": "midi_dress",
        "fill": (42, 40, 39),
        "accent": (28, 28, 30),
        "name": "曜石黑重磅真丝赫本风迷笛连衣裙",
        "category": "one_piece",
        "sub_category": "真丝连衣裙",
        "primary_color": "曜石黑",
        "primary_color_hex": "#2A2827",
        "secondary_color": "",
        "color_temp": "中性",
        "material": "30姆米重磅桑蚕丝",
        "fit_type": "修身",
        "seasons": ["春", "夏", "秋"],
        "temp_min": 16,
        "temp_max": 29,
        "style_tags": ["法式松弛感", "静奢老钱风", "高智感晚宴"],
        "occasions": ["约会看展", "重要会议", "周末休闲"],
        "ai_description": "伞状A字裙摆结合微收腰剪裁，外搭廓形西装或风衣即可完成昼夜无缝切换的高级造型。",
    },
    {
        "slug": "demo_horsebit_loafers",
        "kind": "loafers",
        "fill": (78, 52, 41),
        "accent": (62, 40, 31),
        "name": "摩卡深棕复古马衔扣小牛皮乐福鞋",
        "category": "shoes",
        "sub_category": "乐福鞋",
        "primary_color": "摩卡深棕",
        "primary_color_hex": "#4E3429",
        "secondary_color": "经典卡其",
        "color_temp": "暖调",
        "material": "意大利抛光头层小牛皮",
        "fit_type": "合身",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 5,
        "temp_max": 28,
        "style_tags": ["知识分子风", "温暖复古质感", "都市雅痞通勤"],
        "occasions": ["日常通勤", "重要会议", "约会看展"],
        "ai_description": "温润深棕皮质配暗金马衔扣，鞋型修长秀气，能与焦糖棕包袋或卡其风衣形成绝佳的鞋包色彩呼应。",
    },
    {
        "slug": "demo_caramel_tote",
        "kind": "leather_tote",
        "fill": (156, 90, 60),
        "accent": (132, 72, 45),
        "name": "焦糖棕极简金扣植鞣皮单肩托特包",
        "category": "accessories",
        "sub_category": "单肩托特包",
        "primary_color": "焦糖棕",
        "primary_color_hex": "#9C5A3C",
        "secondary_color": "",
        "color_temp": "暖调",
        "material": "头层植鞣牛皮",
        "fit_type": "合身",
        "seasons": ["春", "夏", "秋", "冬"],
        "temp_min": 0,
        "temp_max": 35,
        "style_tags": ["静奢老钱风", "温暖复古质感", "法式松弛感"],
        "occasions": ["日常通勤", "约会看展", "周末休闲"],
        "ai_description": "挺括有型的梯形包身搭配暖金锁扣，作为全身造型的暖调点睛色，瞬间提升整体穿搭的精致度与完整感。",
    },
]


def ensure_default_records(db: Session, force_reseed_demo: bool = False) -> Dict[str, int]:
    """
    Ensure UserProfile and AISettings exist, and seed the initial Demo Wardrobe if database is empty
    or if `force_reseed_demo=True`.
    """
    profile = db.query(UserProfile).first()
    if not profile:
        profile = UserProfile()
        db.add(profile)
        db.commit()
        db.refresh(profile)

    settings = db.query(AISettings).first()
    if not settings:
        settings = AISettings()
        db.add(settings)
        db.commit()
        db.refresh(settings)

    existing_count = db.query(Garment).count()
    if existing_count > 0 and not force_reseed_demo:
        return {"garments": existing_count}

    if force_reseed_demo:
        db.query(Garment).filter(Garment.is_demo == True).delete()
        db.query(Outfit).filter(Outfit.is_demo == True).delete()
        db.commit()

    created_garments: List[Garment] = []
    for idx, spec in enumerate(DEMO_GARMENTS_SPEC):
        orig_img, cut_img = _draw_garment_illustration(spec["kind"], spec["fill"], spec["accent"])
        orig_file = f"{spec['slug']}_orig.png"
        cut_file = f"{spec['slug']}_cut.png"
        orig_img.save(IMAGES_DIR / "originals" / orig_file, format="PNG")
        cut_img.save(IMAGES_DIR / "cutouts" / cut_file, format="PNG")

        g = Garment(
            name=spec["name"],
            category=spec["category"],
            sub_category=spec["sub_category"],
            original_image_path=f"/images/originals/{orig_file}",
            cutout_image_path=f"/images/cutouts/{cut_file}",
            prefer_original=False,
            primary_color=spec["primary_color"],
            primary_color_hex=spec["primary_color_hex"],
            secondary_color=spec["secondary_color"],
            color_temp=spec["color_temp"],
            material=spec["material"],
            fit_type=spec["fit_type"],
            seasons=spec["seasons"],
            temp_min=spec["temp_min"],
            temp_max=spec["temp_max"],
            style_tags=spec["style_tags"],
            occasions=spec["occasions"],
            ai_description=spec["ai_description"],
            wear_count=2 if idx in (0, 2, 4, 7) else (0 if idx in (5, 6) else 1),
            last_worn_date=(datetime.now() - timedelta(days=5 + idx)).strftime("%Y-%m-%d")
            if idx % 2 == 0
            else None,
            is_favorite=idx in (0, 2, 5, 8),
            is_demo=True,
        )
        db.add(g)
        created_garments.append(g)

    db.commit()
    for g in created_garments:
        db.refresh(g)

    # Create 2 initial curated editorial outfits so Tomorrow's Stylist & Calendar have immediate content
    if len(created_garments) >= 8:
        look1_items = [created_garments[0], created_garments[2], created_garments[5], created_garments[7], created_garments[8]]
        look2_items = [created_garments[1], created_garments[3], created_garments[4], created_garments[7], created_garments[8]]

        outfit1 = Outfit(
            title="Look 01 · 秋日摩卡静奢老钱风",
            subtitle="燕麦羊绒与卡其风衣的同色系渐层叠搭，温柔克制且气场十足",
            occasion="日常通勤",
            mood="松弛优雅、温暖高级",
            weather_snapshot={"city": "上海", "temp_min": 13, "temp_max": 20, "weather_desc": "大部晴朗", "weather_icon": "🌤️"},
            garment_ids=[g.id for g in look1_items],
            role_mapping={g.category: g.id for g in look1_items},
            canvas_layout=build_lookbook_canvas_layout(look1_items),
            color_palette=[
                {"name": g.primary_color, "hex": g.primary_color_hex} for g in look1_items
            ],
            styling_reason="遵循「暖调大地色系渐层法则（Tone-on-Tone）」，从燕麦米白内搭、奶油杏色阔腿裤过渡到经典卡其风衣，再用摩卡乐福鞋与焦糖托特包做深色锚点，全身色彩和谐统一。",
            proportion_analysis="高腰双褶阔腿裤将视觉腰线提升3cm以上，外搭敞开的及膝长风衣形成纵向延伸窄长框线，完美修饰H型身材并衬托暖调肤色。",
            styling_tips="建议将羊绒衫前摆轻塞进西装裤腰头，风衣袖口微挽一折露出纤细手腕，背上焦糖色托特包即刻拥有杂志街拍质感。",
            aesthetic_score=97,
            is_saved=True,
            is_demo=True,
        )

        outfit2 = Outfit(
            title="Look 02 · 都市智性 Clean Fit 雅痞风",
            subtitle="深炭灰羊毛西装碰撞浅蓝牛津衬衫与复古丹宁，利落干练不沉闷",
            occasion="重要会议",
            mood="干练智性、有呼吸感",
            weather_snapshot={"city": "上海", "temp_min": 13, "temp_max": 20, "weather_desc": "大部晴朗", "weather_icon": "🌤️"},
            garment_ids=[g.id for g in look2_items],
            role_mapping={g.category: g.id for g in look2_items},
            canvas_layout=build_lookbook_canvas_layout(look2_items),
            color_palette=[
                {"name": g.primary_color, "hex": g.primary_color_hex} for g in look2_items
            ],
            styling_reason="采用「冷暖8:2智性撞色法则」，深炭灰西装与浅蓝衬衫、复古丹宁构成清冷干练的基底，鞋包采用暖棕小面积呼应，瞬间中和正装的严肃感。",
            proportion_analysis="微垫肩廓形西装优化头肩比，搭配高腰直筒牛仔裤塑造利落直线条，实现「上宽下直」的修长视觉效果。",
            styling_tips="衬衫领口解开第一颗纽扣打造V字呼吸区，衬衫袖边可露出西装袖口1.5cm，增加精致知识分子层次感。",
            aesthetic_score=95,
            is_saved=True,
            is_demo=True,
        )
        db.add(outfit1)
        db.add(outfit2)
        db.commit()
        db.refresh(outfit1)

        # Schedule outfit1 for yesterday as an example history entry
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        if not db.query(CalendarLog).filter(CalendarLog.wear_date == yesterday).first():
            db.add(
                CalendarLog(
                    wear_date=yesterday,
                    outfit_id=outfit1.id,
                    occasion="日常通勤",
                    weather_summary="14°C ~ 21°C 晴朗微风",
                    note="羊绒衫配阔腿裤非常舒服，同事夸配色很有秋日画报感。",
                )
            )
            db.commit()

    return {"garments": len(created_garments)}
