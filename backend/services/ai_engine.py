from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import uuid
from pathlib import Path
import itertools
from typing import Any, Dict, List, Optional, Tuple
import httpx
from PIL import Image, ImageDraw, ImageFont

from . import style_embed
from ..database import BASE_DIR, IMAGES_DIR
from .image_access import own_image, resolve as resolve_image
from ..models import AISettings, Garment, Outfit, UserProfile
from .preferences import pair_score
from .styling_rules import filter_garments_by_gender, infer_target_gender, resolve_profile_gender
from .weather import feels_like, wind_chill_delta


def _encode_image_base64(image_rel_path: str) -> Optional[str]:
    try:
        clean = image_rel_path.lstrip("/")
        full_path = BASE_DIR / "data" / clean
        if not full_path.exists():
            return None
        return base64.b64encode(full_path.read_bytes()).decode("utf-8")
    except Exception:
        return None


def _extract_json_block(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    start_brace = text.find("{")
    start_bracket = text.find("[")
    if start_brace != -1 and (start_bracket == -1 or start_brace < start_bracket):
        end_brace = text.rfind("}")
        if end_brace != -1:
            text = text[start_brace : end_brace + 1]
    elif start_bracket != -1:
        end_bracket = text.rfind("]")
        if end_bracket != -1:
            text = text[start_bracket : end_bracket + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # flash models sometimes add // comments or trailing commas
        cleaned = re.sub(r'(?m)(^|[,\[{\s])//[^\n]*$', r"\1", text)
        cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
        return json.loads(cleaned)


def build_lookbook_canvas_layout(garments: List[Garment]) -> List[Dict[str, Any]]:
    """
    Create an editorial magazine flat-lay collage layout (Lookbook Canvas)
    based on garment categories so items are harmoniously arranged.
    Canvas coordinate system: 600 x 720 virtual units.
    """
    layout: List[Dict[str, Any]] = []
    by_cat: Dict[str, List[Garment]] = {}
    for g in garments:
        by_cat.setdefault(g.category, []).append(g)

    has_outer = bool(by_cat.get("outerwear"))
    has_onepiece = bool(by_cat.get("one_piece"))

    # 1. Outerwear: positioned left-upper, slightly layered behind or beside top
    for idx, g in enumerate(by_cat.get("outerwear", [])):
        layout.append(
            {
                "garment_id": g.id,
                "name": g.name,
                "category": g.category,
                "image_url": g.original_image_path if g.prefer_original else (g.cutout_image_path or g.original_image_path),
                "x": 65 + idx * 20,
                "y": 55 + idx * 15,
                "scale": 1.08,
                "rotation": -3,
                "z_index": 2,
            }
        )

    # 2. Tops: positioned upper-right if outerwear exists, else upper-center
    for idx, g in enumerate(by_cat.get("tops", [])):
        layout.append(
            {
                "garment_id": g.id,
                "name": g.name,
                "category": g.category,
                "image_url": g.original_image_path if g.prefer_original else (g.cutout_image_path or g.original_image_path),
                "x": 275 if has_outer else 185,
                "y": 50 + idx * 20,
                "scale": 0.96 if has_outer else 1.05,
                "rotation": 2 if has_outer else 0,
                "z_index": 3,
            }
        )

    # 3. One-piece dress/jumpsuit
    for idx, g in enumerate(by_cat.get("one_piece", [])):
        layout.append(
            {
                "garment_id": g.id,
                "name": g.name,
                "category": g.category,
                "image_url": g.original_image_path if g.prefer_original else (g.cutout_image_path or g.original_image_path),
                "x": 220 if has_outer else 175,
                "y": 90,
                "scale": 1.15,
                "rotation": 0,
                "z_index": 3,
            }
        )

    # 4. Bottoms: positioned lower-center
    for idx, g in enumerate(by_cat.get("bottoms", [])):
        layout.append(
            {
                "garment_id": g.id,
                "name": g.name,
                "category": g.category,
                "image_url": g.original_image_path if g.prefer_original else (g.cutout_image_path or g.original_image_path),
                "x": 165 + idx * 20,
                "y": 310,
                "scale": 1.08,
                "rotation": -1,
                "z_index": 2 if has_outer else 4,
            }
        )

    # 5. Shoes: positioned bottom-right or bottom-left
    for idx, g in enumerate(by_cat.get("shoes", [])):
        layout.append(
            {
                "garment_id": g.id,
                "name": g.name,
                "category": g.category,
                "image_url": g.original_image_path if g.prefer_original else (g.cutout_image_path or g.original_image_path),
                "x": 360 if not has_onepiece else 350,
                "y": 495 + idx * 15,
                "scale": 0.78,
                "rotation": 4,
                "z_index": 5,
            }
        )

    # 6. Accessories: positioned right-middle or lower-left accent
    for idx, g in enumerate(by_cat.get("accessories", [])):
        layout.append(
            {
                "garment_id": g.id,
                "name": g.name,
                "category": g.category,
                "image_url": g.original_image_path if g.prefer_original else (g.cutout_image_path or g.original_image_path),
                "x": 380 if idx == 0 else 55,
                "y": 255 if idx == 0 else 460,
                "scale": 0.76,
                "rotation": 3 if idx == 0 else -4,
                "z_index": 6,
            }
        )

    return layout


async def call_llm(
    system_prompt: str,
    user_prompt: str,
    settings: AISettings,
    image_b64: Optional[str] = None,
) -> Optional[str]:
    """
    Unified caller supporting both Cloud OpenAI-Compatible APIs and Local Ollama.
    Returns raw text response or None if unconfigured / unreachable.
    """
    if settings.active_provider == "local_ollama":
        base_url = settings.ollama_base_url.rstrip("/")
        model = settings.ollama_vision_model or "qwen2.5vl:7b"
        msg: Dict[str, Any] = {"role": "user", "content": f"{system_prompt}\n\n{user_prompt}"}
        if image_b64:
            msg["images"] = [image_b64]
        payload = {
            "model": model,
            "messages": [msg],
            "stream": False,
            "options": {"temperature": 0.4},
        }
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                resp = await client.post(f"{base_url}/api/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()
                return data.get("message", {}).get("content", "")
        except Exception:
            return None

    # Default: Cloud OpenAI-Compatible API
    base_url, api_key = (settings.openai_base_url or "").rstrip("/"), (settings.openai_api_key or "").strip()
    split_text = not image_b64 and (getattr(settings, "text_base_url", "") or "").strip()
    if split_text:  # text model on its own service (e.g. DeepSeek), vision stays on the main one
        base_url = settings.text_base_url.strip().rstrip("/")
        api_key = (settings.text_api_key or "").strip() or api_key
    if not api_key:
        return None
    model = settings.openai_vision_model if image_b64 else (settings.openai_text_model or settings.openai_vision_model)

    if image_b64:
        user_content: Any = [
            {"type": "text", "text": user_prompt},
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{image_b64}"},
            },
        ]
    else:
        user_content = user_prompt

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.5,
    }
    if "api.deepseek.com" in base_url:
        # DeepSeek models think by default: slower, and temperature is ignored. Outfit picking doesn't need it.
        payload["thinking"] = {"type": "disabled"}
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        # outfit review prompts are long; flash-tier models can need ~40s+
        async with httpx.AsyncClient(timeout=40.0 if image_b64 else 90.0) as client:
            resp = await client.post(f"{base_url}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
    except Exception:
        return None


STYLE_VOCAB = [
    "极简智性 (Clean Fit)", "法式松弛感", "静奢老钱风 (Quiet Luxury)", "都市雅痞通勤",
    "知识分子风", "日系 CityBoy/Girl", "温暖复古质感", "韩系简约氛围", "休闲运动", "户外机能",
]
OCCASION_VOCAB = ["日常通勤", "重要会议", "约会看展", "周末休闲", "户外旅行", "聚餐派对"]
FIT_VOCAB = ["修身", "合身", "宽松", "短款", "高腰"]
CATEGORY_VOCAB = {"tops", "outerwear", "bottoms", "one_piece", "shoes", "accessories"}

# Typical comfortable range (°C) by category when the vision model gives nonsense
_DEFAULT_TEMP = {
    "tops": (12, 26), "outerwear": (0, 18), "bottoms": (5, 28),
    "one_piece": (16, 30), "shoes": (0, 30), "accessories": (-10, 35),
}


# Representative palette entry per family, used when the vision model's colour wins
_FAMILY_PALETTE = {
    "white": ("云朵纯白", "#F2F4F8", "中性"), "grey": ("高级中灰", "#80828A", "冷调"),
    "black": ("曜石黑", "#1C1C1E", "中性"), "beige": ("奶油杏色", "#E8DAC6", "暖调"),
    "brown": ("驼色", "#B28E68", "暖调"), "blue": ("复古丹宁蓝", "#526A8E", "冷调"),
    "green": ("复古橄榄绿", "#556246", "暖调"), "red": ("勃艮第酒红", "#6C222E", "暖调"),
    "pink": ("茱萸粉", "#DAAFB2", "暖调"), "yellow": ("鹅绒暖黄", "#EED694", "暖调"),
    "purple": ("薰衣草灰紫", "#B2A8C4", "冷调"), "orange": ("赤陶橘红", "#B85D43", "暖调"),
}


def _review_color_with_vision(pixel_colors: Dict[str, Any], vision_color: str) -> Optional[Dict[str, Any]]:
    """
    Pixel colour is precise under normal light but follows colour casts (a white
    jacket under night shop lights reads as lavender). If the vision model names
    a different colour family and the pixel reading is untrustworthy — dark
    scene, or a pale low-saturation tint typical of a cast — use the model's colour.
    """
    if not vision_color:
        return None
    v_fam = _color_family(vision_color)
    p_name = pixel_colors.get("primary_color", "")
    p_fam = _color_family(p_name)
    if v_fam == "other" or v_fam == p_fam:
        return None
    # beige vs white, grey vs black etc. are shade disagreements, not casts
    near = [{"white", "beige"}, {"grey", "black"}, {"grey", "white"}, {"beige", "brown"}]
    if {v_fam, p_fam} in near:
        return None
    hex_val = str(pixel_colors.get("primary_color_hex") or "")
    try:
        r, g, b = (int(hex_val.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / mx if mx else 0.0
    except ValueError:
        sat = 0.0
    dark_scene = bool(pixel_colors.get("scene_dark"))
    pale_tint = sat < 0.28 and p_fam not in ("white", "grey", "black")
    if not (dark_scene or pale_tint):
        return None
    name, hx, temp = _FAMILY_PALETTE.get(v_fam, (vision_color, hex_val, "中性"))
    # If the model's own wording already is a palette name, keep it
    from .image_proc import COLOR_FAMILY, FASHION_COLORS

    for pname, rgb, ptemp in FASHION_COLORS:
        if pname in vision_color or vision_color in pname:
            name, temp = pname, ptemp
            hx = "#{:02X}{:02X}{:02X}".format(*rgb)
            break
    return {
        "primary_color": name,
        "primary_color_hex": hx,
        "color_temp": temp,
        "color_source": "vision_review",
        "color_review_note": f"像素读数为{p_name}，结合视觉模型判断为{vision_color}（{'夜间/暗光' if dark_scene else '疑似灯光偏色'}）",
    }


def _normalize_garment_attrs(parsed: Dict[str, Any], pixel_colors: Dict[str, str]) -> Dict[str, Any]:
    """Map free-form vision-model output onto the vocabularies the stylist engine scores on."""
    cat = parsed.get("category")
    vision_color = str(parsed.get("primary_color") or "")
    # Colour: pixel extraction gives standardised palette names the engine understands
    for k in ("primary_color", "primary_color_hex", "color_temp"):
        if pixel_colors.get(k):
            parsed[k] = pixel_colors[k]
    parsed["color_source"] = "pixel"
    reviewed = _review_color_with_vision(pixel_colors, vision_color)
    if reviewed:
        parsed.update(reviewed)
    if pixel_colors.get("secondary_color"):
        parsed["secondary_color"] = pixel_colors["secondary_color"]
        parsed["secondary_color_hex"] = pixel_colors.get("secondary_color_hex", "")

    # Flash-tier models sometimes echo the prompt template back as the value
    for k in ("name", "sub_category", "material", "ai_description"):
        v = str(parsed.get(k) or "")
        if "如：" in v or "兼具美感" in v or "必须从" in v:
            parsed.pop(k, None)

    fit = str(parsed.get("fit_type") or "")
    parsed["fit_type"] = next((f for f in FIT_VOCAB if f in fit), "合身")

    def pick(values: Any, vocab: List[str], fallback: List[str]) -> List[str]:
        out = []
        for v in values if isinstance(values, list) else []:
            v = str(v)
            hit = next((t for t in vocab if t == v or _strip_tag(t) in v or v in t), None)
            if hit and hit not in out:
                out.append(hit)
        return out[:3] or fallback

    parsed["style_tags"] = pick(parsed.get("style_tags"), STYLE_VOCAB, ["极简智性 (Clean Fit)"])
    parsed["occasions"] = pick(parsed.get("occasions"), OCCASION_VOCAB, ["日常通勤", "周末休闲"])

    d_lo, d_hi = _DEFAULT_TEMP.get(cat, (10, 26))
    try:
        lo, hi = int(parsed.get("temp_min", d_lo)), int(parsed.get("temp_max", d_hi))
    except (TypeError, ValueError):
        lo, hi = d_lo, d_hi
    lo, hi = max(-15, min(lo, 35)), max(-5, min(hi, 40))
    if hi < lo:
        lo, hi = hi, lo
    # A garment is wearable across a range; outer layers even more so because
    # they come off when it warms up. Flash-tier models often give tiny windows.
    min_span = 18 if cat == "outerwear" else 8
    if hi - lo < min_span:
        hi = lo + min_span
    parsed["temp_min"], parsed["temp_max"] = lo, hi
    tg = str(parsed.get("target_gender") or "").strip().lower()
    if tg not in ("male", "female", "unisex"):
        tg = infer_target_gender(
            name=str(parsed.get("name") or ""),
            category=str(cat or ""),
            sub_category=str(parsed.get("sub_category") or ""),
            ai_description=str(parsed.get("ai_description") or ""),
            style_tags=parsed.get("style_tags"),
        )
    parsed["target_gender"] = tg
    return parsed


async def analyze_garment_with_ai(
    image_bytes: bytes,
    filename: str,
    extracted_colors: Dict[str, str],
    settings: AISettings,
) -> Dict[str, Any]:
    """
    Analyze uploaded clothing image via Vision LLM, or smart heuristic fallback if no API key configured yet.
    """
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    p_color = extracted_colors.get("primary_color", "燕麦米白")
    p_hex = extracted_colors.get("primary_color_hex", "#EAE5DC")
    s_color = extracted_colors.get("secondary_color", "")
    c_temp = extracted_colors.get("color_temp", "中性")

    system_prompt = (
        "你是一位资深时尚杂志视觉总监与服装商品专家。请仔细观察用户上传的现实衣物照片，"
        "提取精准的结构化服装属性，只返回合法的 JSON 对象，不要包含任何多余解释。"
    )
    user_prompt = f"""
请分析这张衣物图片，并参考图像像素提取到的主色调（{p_color} {p_hex}，{c_temp}），返回如下 JSON 格式：
{{
  "name": "兼具美感与特征的单品名称，如：燕麦米白羊绒麻花针织衫",
  "category": "必须从以下6个值中选一：tops | outerwear | bottoms | one_piece | shoes | accessories",
  "sub_category": "二级品类名称，如：针织衫、衬衫、T恤、风衣、西装外套、牛仔裤、西装裤、半身裙、连衣裙、乐福鞋、运动鞋、单肩包等",
  "primary_color": "衣物在正常日光下的真实主色中文名（忽略照片灯光造成的偏色，如白衣在暖光下仍写白色）",
  "primary_color_hex": "{p_hex}",
  "secondary_color": "辅色调中文名（无则留空）",
  "color_temp": "冷调 | 暖调 | 中性",
  "material": "推测材质，如：精纺羊毛、纯棉牛津纺、复古水洗丹宁、垂坠西装料、头层牛皮等",
  "fit_type": "必须从以下选一：修身 | 合身 | 宽松 | 短款 | 高腰",
  "seasons": ["春", "秋"],
  "temp_min": "整数，单穿/作为外层时舒适的最低气温，如薄衬衫 18、厚毛衣 5、羽绒服 -10",
  "temp_max": "整数，舒适的最高气温，如薄衬衫 30、厚毛衣 18、羽绒服 10；与 temp_min 至少相差 8",
  "style_tags": ["从以下选 1-3 个：{' | '.join(STYLE_VOCAB)}"],
  "occasions": ["从以下选 1-3 个：{' | '.join(OCCASION_VOCAB)}"],
  "ai_description": "50字以内的视觉特征描述与搭配建议，重点说明领型、剪裁廓形、肌理感及适合搭配的单品类型。"
}}
"""
    raw = await call_llm(system_prompt, user_prompt, settings, image_b64=b64)
    if raw:
        try:
            parsed = _extract_json_block(raw)
            if isinstance(parsed, dict) and parsed.get("category") in {
                "tops",
                "outerwear",
                "bottoms",
                "one_piece",
                "shoes",
                "accessories",
            }:
                parsed = _normalize_garment_attrs(parsed, extracted_colors)
                parsed["ai_source"] = settings.active_provider
                return parsed
        except Exception:
            pass

    # Smart filename + color + aspect-ratio heuristic when offline / before API key is configured
    fname = filename.lower()
    cat = "tops"
    sub = "质感上衣"
    fit = "合身"
    mat = "精选棉毛混纺"
    t_min, t_max = 14, 24
    seasons = ["春", "秋"]

    if any(k in fname for k in ["coat", "jacket", "blazer", "suit", "wind", "外套", "风衣", "西装", "大衣", "夹克", "羽绒"]):
        cat, sub, fit, mat, t_min, t_max, seasons = "outerwear", "廓形外套", "宽松", "挺括精纺面料", 8, 20, ["春", "秋", "冬"]
    elif any(k in fname for k in ["pant", "jean", "trouser", "skirt", "short", "裤", "牛仔", "半裙", "裙"]):
        cat, sub, fit, mat, t_min, t_max, seasons = "bottoms", "高腰直筒下装", "高腰", "垂坠质感面料", 10, 26, ["春", "夏", "秋", "冬"]
    elif any(k in fname for k in ["dress", "连衣裙", "连体"]):
        cat, sub, fit, mat, t_min, t_max, seasons = "one_piece", "质感连衣裙", "合身", "亲肤垂感面料", 18, 28, ["春", "夏", "秋"]
    elif any(k in fname for k in ["shoe", "boot", "loafer", "sneaker", "鞋", "靴"]):
        cat, sub, fit, mat, t_min, t_max, seasons = "shoes", "百搭鞋履", "合身", "头层牛皮/麂皮", 5, 30, ["春", "夏", "秋", "冬"]
    elif any(k in fname for k in ["bag", "hat", "scarf", "belt", "包", "帽", "围巾", "配饰"]):
        cat, sub, fit, mat, t_min, t_max, seasons = "accessories", "质感包袋配饰", "合身", "植鞣皮具/精工", 0, 35, ["春", "夏", "秋", "冬"]
    elif any(k in fname for k in ["shirt", "衬衫"]):
        cat, sub, fit, mat, t_min, t_max, seasons = "tops", "廓形衬衫", "宽松", "高支纯棉", 16, 26, ["春", "夏", "秋"]
    elif any(k in fname for k in ["knit", "sweater", "针织", "毛衣"]):
        cat, sub, fit, mat, t_min, t_max, seasons = "tops", "软糯针织衫", "合身", "羊毛羊绒混纺", 10, 21, ["春", "秋", "冬"]

    return {
        "name": f"{p_color}{sub}",
        "category": cat,
        "sub_category": sub,
        "primary_color": p_color,
        "primary_color_hex": p_hex,
        "secondary_color": s_color,
        "color_temp": c_temp,
        "material": mat,
        "fit_type": fit,
        "seasons": seasons,
        "temp_min": t_min,
        "temp_max": t_max,
        "style_tags": ["极简智性 (Clean Fit)", "松弛感", "日常百搭"],
        "occasions": ["日常通勤", "周末休闲", "约会看展"],
        "ai_description": f"以{p_color}（{c_temp}）为主基调的{sub}，剪裁{fit}，适合与中性色或同色系深浅单品做层次搭配。",
        "target_gender": infer_target_gender(f"{p_color}{sub}", cat, sub),
        "ai_source": "local_smart_extractor",
    }


def _score_color_harmony(items: List[Garment]) -> Tuple[int, str]:
    """
    Evaluate aesthetic color harmony across selected garments using the 3-Color & Tone-on-Tone rule.
    """
    temps = [g.color_temp for g in items if g.color_temp]
    colors = [g.primary_color for g in items if g.primary_color]
    unique_colors = list(dict.fromkeys(colors))

    warm_count = sum(1 for t in temps if "暖" in t)
    cool_count = sum(1 for t in temps if "冷" in t)

    if warm_count >= 2 and cool_count == 0:
        return 96, f"采用「暖调同色系深浅叠搭（Tone-on-Tone）」，{ '、'.join(unique_colors[:3]) }之间形成温润高级的视觉过渡，极具秋日画报感。"
    if cool_count >= 2 and warm_count == 0:
        return 95, f"遵循「清冷智性配色法则」，以{ '、'.join(unique_colors[:3]) }构建克制利落的都市极简秩序感。"
    if warm_count >= 1 and cool_count >= 1:
        return 94, f"运用「冷暖小面积撞色平衡」，以中性过渡色衔接{ '、'.join(unique_colors[:3]) }，打破沉闷同时保持全身不超三色的克制审美。"
    return 93, f"以经典无彩色与大地色系（{ '、'.join(unique_colors[:3]) }）为主轴，视觉干净耐看，突出面料本身的肌理质感。"


async def generate_stylist_outfits(
    garments: List[Garment],
    profile: UserProfile,
    weather: Dict[str, Any],
    occasion: str,
    mood: str,
    must_include_ids: List[int],
    wake_up_idle: bool,
    recent_worn_ids: List[int],
    settings: AISettings,
    preferences: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Two-stage aesthetic outfit recommendation engine:
    1. Filter & group wardrobe items by category, weather suitability, and cooldown.
    2. Use LLM (if configured) + Golden Styling Rules to synthesize 3 distinct editorial looks.
    """
    t_min = weather.get("temp_min", 13)
    t_max = weather.get("temp_max", 21)
    # a wide day/night spread only calls for a coat when the morning is actually cool;
    # judged on the felt range (wind chill + the user's 怕冷/怕热 offset)
    need_outerwear = _needs_outerwear(weather, profile, preferences)

    user_gender = resolve_profile_gender(profile)
    gender_filtered = filter_garments_by_gender(garments, user_gender, must_include_ids)
    if len(gender_filtered) >= 2:
        garments = gender_filtered

    garment_map = {g.id: g for g in garments}

    rule_kwargs = dict(
        garments=garments,
        profile=profile,
        weather=weather,
        occasion=occasion,
        mood=mood,
        must_include_ids=must_include_ids,
        wake_up_idle=wake_up_idle,
        recent_worn_ids=recent_worn_ids,
        need_outerwear=need_outerwear,
        preferences=preferences,
    )
    # Stage 1 — the rule engine proposes candidates that already satisfy the hard
    # constraints (temperature, complete outfit, must-include, cooldown, colour count).
    candidates = _rule_based_aesthetic_looks(**rule_kwargs, max_looks=6, max_gap=22)
    if candidates:
        # Only let the LLM see candidates that are about as weather-appropriate
        # as the best available one — it optimises for vibe, not warmth.
        best_pen = min(c["temp_penalty"] for c in candidates)
        candidates = [c for c in candidates if c["temp_penalty"] <= best_pen + 5]
    default_looks = candidates[:3]
    if candidates:
        best = candidates[0]["rule_score"]
        default_looks = [c for c in candidates[:3] if c["rule_score"] >= best - 15] or candidates[:1]

    # Stage 2 — the LLM picks the candidates that best fit occasion / mood / taste
    # and writes the editorial copy. It cannot invent items, so it cannot break
    # the hard constraints or describe garments that aren't in the look.
    parsed_looks: List[Dict[str, Any]] = []
    if len(candidates) >= 1:
        targets = _weather_targets(weather, profile, preferences)
        item_scores = {
            g.id: _item_pref_score(g, profile, occasion, mood, must_include_ids, wake_up_idle, recent_worn_ids)
            + _learned_item_bonus(preferences, g.id, occasion)
            for g in garments
        }

        def rescore(ids: List[int]):
            combo = [garment_map[i] for i in ids if i in garment_map]
            cats = {g.category for g in combo}
            if not (cats & {"tops", "one_piece"}) or not (cats & {"bottoms", "one_piece"}):
                return None
            sc, notes = _score_combo(combo, item_scores, targets, need_outerwear, profile, weather, occasion)
            sc += _learned_pair_bonus(preferences, ids)
            return sc, notes.get("temp_penalty", 0), notes

        # Wardrobe pool the stylist may swap from or compose freely with: the
        # weather-appropriate items per category, ranked, plus a random few so
        # less-worn pieces get a chance too.
        rng = random.Random()
        swap_pool: List[Garment] = []
        for cat, k in (("tops", 8), ("outerwear", 6), ("bottoms", 8), ("one_piece", 4),
                       ("shoes", 6), ("accessories", 6)):
            target = targets["outer"] if cat == "outerwear" else targets["other"]
            items = [g for g in garments if g.category == cat and _temp_penalty(g, target) <= 4]
            items.sort(key=lambda g: -(item_scores[g.id] - 2.5 * _temp_penalty(g, target)))
            head, rest = items[: k - 2], items[k - 2:]
            swap_pool.extend(head + rng.sample(rest, min(2, len(rest))))

        parsed_looks = await _llm_pick_and_write(
            candidates, garment_map, profile, weather, occasion, mood, settings,
            swap_pool=swap_pool, rescore=rescore, preferences=preferences,
            must_include_ids=must_include_ids,
        )
        if parsed_looks and swap_pool and not any(l.get("source") == "stylist" for l in parsed_looks):
            # The picker copied the rule candidates: ask once more, only for an original look
            taken = {frozenset(c["garment_ids"]) for c in candidates} | {frozenset(l["garment_ids"]) for l in parsed_looks}
            free = await _llm_free_look(
                swap_pool, taken, garment_map, profile, weather, occasion, mood, settings,
                rescore, candidates, must_include_ids, parsed_looks,
            )
            if free:
                parsed_looks = parsed_looks[:2] + [free]
    # Top up with the rule engine's own picks if the LLM returned too few
    def _clothes(l):
        return {i for i in l["garment_ids"] if i in garment_map and garment_map[i].category != "accessories"}

    top_up = default_looks + [c for c in candidates if c not in default_looks]
    for d in top_up:
        if len(parsed_looks) >= len(default_looks):
            break
        if all(len(_clothes(d) - _clothes(l)) >= 2 for l in parsed_looks):
            parsed_looks.append(d)

    for i, look in enumerate(parsed_looks):
        look["title"] = re.sub(r"^Look\s*[\dNn]+", f"Look {i + 1:02d}", str(look.get("title", "")))

    # Enrich each look with canvas_layout, color_palette, role_mapping
    final_results: List[Dict[str, Any]] = []
    for look in parsed_looks:
        selected_garments = [garment_map[gid] for gid in look["garment_ids"] if gid in garment_map]
        canvas_layout = build_lookbook_canvas_layout(selected_garments)
        palette = []
        seen_hex = set()
        role_map = {}
        for g in selected_garments:
            role_map[g.category] = g.id
            if g.primary_color_hex and g.primary_color_hex not in seen_hex:
                seen_hex.add(g.primary_color_hex)
                palette.append({"name": g.primary_color, "hex": g.primary_color_hex})

        final_results.append(
            {
                "title": look.get("title", "Look · 都市极简画报穿搭"),
                "subtitle": look.get("subtitle", f"适配 {t_min}°C~{t_max}°C {occasion}"),
                "occasion": occasion,
                "mood": mood,
                "weather_snapshot": weather,
                "garment_ids": [g.id for g in selected_garments],
                "garments": [
                    {
                        "id": g.id,
                        "name": g.name,
                        "category": g.category,
                        "sub_category": g.sub_category,
                        "primary_color": g.primary_color,
                        "primary_color_hex": g.primary_color_hex,
                        "material": g.material,
                        "fit_type": g.fit_type,
                        "image_url": g.original_image_path
                        if g.prefer_original
                        else (g.cutout_image_path or g.original_image_path),
                    }
                    for g in selected_garments
                ],
                "role_mapping": role_map,
                "canvas_layout": canvas_layout,
                "color_palette": palette,
                "styling_reason": look.get("styling_reason", ""),
                "proportion_analysis": look.get("proportion_analysis", ""),
                "styling_tips": look.get("styling_tips", ""),
                "aesthetic_score": look.get("aesthetic_score", 95),
                "rule_good": look.get("rule_good", []),
                "rule_bad": look.get("rule_bad", []),
                "review": look.get("review", ""),
                "swapped": look.get("swapped"),
                "source": look.get("source", "rules"),
                "theme": look.get("theme", ""),
            }
        )

    return final_results


# --------------------------------------------------------------------------
# Offline rule engine: enumerate outfit combinations and score them
# --------------------------------------------------------------------------

_NEUTRAL_FAMILIES = {"white", "grey", "black", "beige", "brown"}
_BASE_CATS = ("tops", "bottoms", "one_piece")

_FAMILY_KEYWORDS = [
    ("black", "黑"), ("grey", "灰"), ("white", "白"), ("beige", "杏"), ("beige", "卡其"),
    ("beige", "米"), ("brown", "棕"), ("brown", "驼"), ("brown", "咖"), ("blue", "蓝"),
    ("blue", "丹宁"), ("green", "绿"), ("red", "红"), ("pink", "粉"), ("yellow", "黄"),
    ("purple", "紫"), ("orange", "橘"), ("orange", "橙"),
]

_TEXTURE_KEYWORDS = [
    ("soft", ("羊绒", "针织", "羊毛", "毛衣", "马海", "绒", "棉")),
    ("structured", ("丹宁", "牛仔", "西装", "皮", "呢", "挺括", "工装", "帆布", "羽绒")),
    ("drape", ("垂", "真丝", "缎", "雪纺", "醋酸", "天丝")),
]


def _color_family(name: str) -> str:
    from .image_proc import COLOR_FAMILY

    if name in COLOR_FAMILY:
        return COLOR_FAMILY[name]
    for fam, kw in _FAMILY_KEYWORDS:
        if kw in (name or ""):
            return fam
    return "other"


def _hex_lum(hex_val: str) -> float:
    try:
        h = (hex_val or "").lstrip("#")
        r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
        return 0.299 * r + 0.587 * g + 0.114 * b
    except Exception:
        return 128.0


def _texture(g: Garment) -> Optional[str]:
    text = f"{g.material or ''}{g.sub_category or ''}{g.name or ''}"
    for tex, kws in _TEXTURE_KEYWORDS:
        if any(k in text for k in kws):
            return tex
    return None


def _temp_penalty(g: Garment, target: float) -> float:
    lo = g.temp_min if g.temp_min is not None else 10
    hi = g.temp_max if g.temp_max is not None else 26
    return max(0.0, lo - target) + max(0.0, target - hi)


def _temp_targets(t_min: float, t_max: float, wind_kmh: float = 0.0, bias: float = 0.0) -> Dict[str, float]:
    """
    Target temperatures per layer, in *felt* degrees: wind chill applies to
    whatever is exposed outdoors, and `bias` is the user's personal offset
    (negative = 怕冷, dress as if it were colder; positive = 怕热).
    """
    lo = feels_like(t_min, wind_kmh, bias)
    hi = feels_like(t_max, wind_kmh, bias)
    return {
        # Outerwear must handle the coldest, windiest part of the day
        "outer": lo,
        # Base layers under a jacket must be comfortable once it comes off
        # (indoors / sheltered, so no wind chill — only the personal bias)
        "base_with_outer": t_max + bias,
        # Without a jacket the base layer carries the chilly, windy morning too
        "base_alone": lo + (hi - lo) * 0.3,
        "other": (lo + hi) / 2,
    }


def _thermal_bias(profile: Optional[UserProfile], preferences: Optional[Dict[str, Any]] = None) -> float:
    """Total personal offset in °C (negative = dress warmer): the 怕冷/怕热 setting
    from the profile plus the calibration learned from "too cold / too hot" dislikes
    (preferences["temp_offset"], positive = felt colder, so it is subtracted)."""
    try:
        manual = max(-5.0, min(5.0, float(getattr(profile, "thermal_bias", 0) or 0)))
    except (TypeError, ValueError):
        manual = 0.0
    learned = float((preferences or {}).get("temp_offset", 0.0) or 0.0)
    return manual - learned


def _weather_targets(weather: Dict[str, Any], profile: Optional[UserProfile],
                     preferences: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    return _temp_targets(
        float(weather.get("temp_min", 13)),
        float(weather.get("temp_max", 21)),
        float(weather.get("wind_kmh") or 0),
        _thermal_bias(profile, preferences),
    )


def _needs_outerwear(weather: Dict[str, Any], profile: Optional[UserProfile],
                     preferences: Optional[Dict[str, Any]] = None) -> bool:
    """Same rule as before, applied to the felt range instead of the forecast."""
    wind, bias = float(weather.get("wind_kmh") or 0), _thermal_bias(profile, preferences)
    lo = feels_like(float(weather.get("temp_min", 13)), wind, bias)
    hi = feels_like(float(weather.get("temp_max", 21)), wind, bias)
    return (lo + hi) / 2 < 22 or (hi - lo >= 7 and lo < 20)


def _feels_note(weather: Dict[str, Any], profile: Optional[UserProfile],
                preferences: Optional[Dict[str, Any]] = None) -> str:
    """'，体感约 4~12°C（风大、偏怕冷）' when the felt range differs from the forecast."""
    t_min, t_max = float(weather.get("temp_min", 13)), float(weather.get("temp_max", 21))
    wind, bias = float(weather.get("wind_kmh") or 0), _thermal_bias(profile, preferences)
    lo, hi = round(feels_like(t_min, wind, bias)), round(feels_like(t_max, wind, bias))
    if abs(lo - t_min) < 1 and abs(hi - t_max) < 1:
        return ""
    why = []
    if wind_chill_delta(t_min, wind) <= -1:
        why.append(f"风大 {round(wind)}km/h")
    if bias <= -1:
        why.append("用户怕冷")
    elif bias >= 1:
        why.append("用户怕热")
    return f"，体感约 {lo}~{hi}°C" + (f"（{'、'.join(why)}）" if why else "")


def _strip_tag(tag: str) -> str:
    return re.split(r"[\s(（]", tag or "", maxsplit=1)[0]


def _tag_match(a: str, b: str) -> bool:
    """'法式松弛' matches '法式松弛感', '极简智性' matches '极简智性 (Clean Fit)'."""
    a, b = (a or "").strip(), (b or "").strip()
    if len(a) < 2 or len(b) < 2:
        return False
    return a == b or a in b or b in a


def _item_pref_score(
    g: Garment,
    profile: UserProfile,
    occasion: str,
    mood: str,
    must_include_ids: List[int],
    wake_up_idle: bool,
    recent_worn_ids: List[int],
) -> float:
    score = 0.0
    if g.id in must_include_ids:
        score += 100
    if g.id in recent_worn_ids:
        score -= 12
    if wake_up_idle and (g.wear_count or 0) == 0:
        score += 8
    if g.is_favorite:
        score += 3
    occ = occasion or ""
    if any(o and (o in occ or occ in o) for o in (g.occasions or [])):
        score += 3
    # Item-level formality vs occasion, so formal pieces reach the candidate pool
    from .styling_rules import _OCCASION_FORMALITY, formality

    if g.category != "accessories" and occ in _OCCASION_FORMALITY:
        lo, hi = _OCCASION_FORMALITY[occ]
        f = formality(g)
        score -= 2.5 * (max(0, lo - f) + max(0, f - hi))
    preferred = {_strip_tag(t) for t in (profile.preferred_styles or [])}
    tags = {_strip_tag(t) for t in (g.style_tags or [])}
    score += 1.5 * sum(1 for p in preferred if any(_tag_match(p, t) for t in tags))
    if mood:
        blob = f"{g.name}{g.sub_category}{g.material}{''.join(g.style_tags or [])}{g.primary_color}"
        score += 2.0 * sum(1 for t in tags if t and t in mood)
        score += 1.0 * sum(1 for kw in re.findall(r"[一-鿿]{2}", mood) if kw in blob)
    return score


async def _llm_free_look(
    pool: List[Garment],
    taken: set,
    garment_map: Dict[int, Garment],
    profile: UserProfile,
    weather: Dict[str, Any],
    occasion: str,
    mood: str,
    settings: AISettings,
    rescore,
    candidates: List[Dict[str, Any]],
    must_include_ids: List[int],
    chosen: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Second, narrower ask: one original look that differs from everything already shown."""
    t_min, t_max = weather.get("temp_min", 13), weather.get("temp_max", 21)
    shown = "\n".join(
        "- " + " + ".join(garment_map[i].name for i in l["garment_ids"] if i in garment_map) for l in chosen
    )
    must = "、".join(garment_map[i].name for i in must_include_ids if i in garment_map)
    system_prompt = (
        "你是有鲜明个人风格的造型师。用户已经看到几套稳妥的搭配，现在请你只用给定单品，"
        "搭一套有明确主题、让人眼前一亮的方案：可以是一个亮点色、意想不到的材质对比、"
        "风格混搭或同色系深浅叠穿。必须适合当天气温和场合，只返回 JSON 对象。气温提示：外套早晚穿、中午可脱，所以外套里面的内搭要适合白天最高温，不要在外套里再穿很厚的毛衣。"
    )
    user_prompt = f"""【用户】{profile.gender_style}，{profile.height_cm}cm，{profile.body_shape}，肤色：{profile.skin_tone}；偏好：{'、'.join(profile.preferred_styles or [])}；避雷：{profile.avoid_elements}
【明天】{t_min}~{t_max}°C{_feels_note(weather, profile)} {weather.get('weather_desc', '')}；场合：{occasion}；心情：{mood or '无'}{('；必须包含：' + must) if must else ''}
【已展示过的搭配（不要重复，至少换掉其中 2 件）】
{shown}
【可用单品】
{chr(10).join(f"[{g.id}]" + _garment_line(g) for g in pool)}

返回：{{"items": [单品ID：一件上衣+一件下装或一件连衣裙，可加外套、鞋，配饰最多两件], "theme": "一句话创意主题",
"title": "6-14字杂志感标题", "subtitle": "20字内", "styling_reason": "60-90字", "proportion_analysis": "40-60字",
"styling_tips": "30-50字", "fit_score": 1到10}}"""
    raw = await call_llm(system_prompt, user_prompt, settings)
    if not raw:
        return None
    try:
        data = _extract_json_block(raw)
    except Exception:
        return None
    if isinstance(data, list):
        data = data[0] if data else None
    if not isinstance(data, dict):
        return None
    pool_ids = {g.id for g in pool}
    best_rule = candidates[0]["rule_score"]
    best_pen = min(c.get("temp_penalty", 0) for c in candidates)
    return _accept_free_look(data, garment_map, pool_ids, rescore, best_rule, best_pen, must_include_ids, taken)


def _accept_free_look(
    item: Dict[str, Any],
    garment_map: Dict[int, Garment],
    pool_ids: set,
    rescore,
    best_rule: float,
    best_pen: float,
    must_include_ids: List[int],
    taken: set,
) -> Optional[Dict[str, Any]]:
    """Validate a look the LLM composed itself; the rule engine keeps the veto on
    warmth, completeness and must-include, but allows a wider quality gap than
    for swaps so creative pairings that the scoring under-rates can survive."""
    ids: List[int] = []
    for v in item.get("items") or []:
        try:
            gid = int(v.get("id") if isinstance(v, dict) else v)
        except (TypeError, ValueError):
            return None
        if gid not in garment_map or gid not in pool_ids or gid in ids:
            return None
        ids.append(gid)
    cats = [garment_map[i].category for i in ids]
    if any(cats.count(c) > (2 if c == "accessories" else 1) for c in set(cats)) \
            or not set(must_include_ids) <= set(ids):
        return None
    if "one_piece" in cats and ("tops" in cats or "bottoms" in cats):
        return None
    if any(len(set(ids) - t) < 2 for t in taken):
        return None  # too close to a look already shown
    res = rescore(ids)
    if not res:
        return None
    sc, pen, notes = res
    if pen > best_pen + 5 or sc < best_rule - 20:
        return None
    try:
        fit = max(1, min(10, int(item.get("fit_score", 8))))
    except (TypeError, ValueError):
        fit = 8
    look: Dict[str, Any] = {
        "garment_ids": ids,
        "rule_score": round(sc, 1),
        "rule_good": notes.get("rule_good", []),
        "rule_bad": notes.get("rule_bad", []),
        "temp_penalty": round(pen, 1),
        "review": str(item.get("review") or ""),
        "source": "stylist",
        "theme": str(item.get("theme") or "").strip(),
        "title": "Look 0N · 造型师提案",
        "subtitle": "",
        "styling_reason": "",
        "proportion_analysis": "",
        "styling_tips": "",
    }
    for k in ("title", "subtitle", "styling_reason", "proportion_analysis", "styling_tips"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            look[k] = v.strip()
    if not look["subtitle"]:
        look["subtitle"] = look["theme"]
    if not str(look["title"]).startswith("Look"):
        look["title"] = f"Look 0N · {look['title']}"
    look["aesthetic_score"] = int(max(80, min(98, 90 - (best_rule - sc) * 0.5 + (fit - 7) * 2)))
    return look


def _score_combo(
    combo: List[Garment],
    item_scores: Dict[int, float],
    targets: Dict[str, float],
    need_outerwear: bool,
    profile: UserProfile,
    weather: Dict[str, Any],
    occasion: str = "",
) -> Tuple[float, Dict[str, Any]]:
    by_cat = {g.category: g for g in combo}
    has_outer = "outerwear" in by_cat
    score = sum(item_scores.get(g.id, 0.0) for g in combo)
    notes: Dict[str, Any] = {}

    # --- Temperature fit -------------------------------------------------
    temp_pen = 0.0
    for g in combo:
        if g.category == "outerwear":
            temp_pen += 2.5 * _temp_penalty(g, targets["outer"])
        elif g.category in _BASE_CATS:
            if has_outer:
                temp_pen += 2.5 * _temp_penalty(g, targets["base_with_outer"])
            else:
                temp_pen += 2.5 * _temp_penalty(g, targets["base_alone"])
                temp_pen += 1.8 * _temp_penalty(g, targets["base_with_outer"])
            if has_outer:
                # still needs to be wearable under the coat in the morning
                temp_pen += 0.8 * max(0.0, (g.temp_min or 10) - targets["outer"] - 8)
        elif g.category == "shoes":
            temp_pen += 1.0 * _temp_penalty(g, targets["other"])
    if need_outerwear and not has_outer and targets["outer"] < 16:
        # the colder the morning, the less acceptable going without a coat
        temp_pen += 6 + 1.2 * (16 - targets["outer"])
    score -= temp_pen
    notes["temp_penalty"] = temp_pen

    # --- Colour harmony --------------------------------------------------
    fams = [_color_family(g.primary_color) for g in combo]
    chroma = {f for f in fams if f not in _NEUTRAL_FAMILIES}
    distinct = set(fams)
    if len(distinct) <= 3:
        score += 6
    else:
        score -= 4 * (len(distinct) - 3)
    if len(chroma) >= 3:
        score -= 5 * (len(chroma) - 2)
    temps = [g.color_temp or "中性" for g in combo]
    warm = sum("暖" in t for t in temps)
    cool = sum("冷" in t for t in temps)
    if warm and cool:
        score -= 1.5 * min(warm, cool)
    notes["color_mode"] = (
        "warm" if warm >= 2 and not cool else "cool" if cool >= 2 and not warm else "mix" if warm and cool else "neutral"
    )
    # Echo: shoes / bag share a family with clothing
    clothing_fams = {_color_family(g.primary_color) for g in combo if g.category not in ("shoes", "accessories")}
    echo = [g for g in combo if g.category in ("shoes", "accessories") and _color_family(g.primary_color) in clothing_fams]
    if echo:
        score += 2.5
    notes["echo"] = echo
    # Light/dark rhythm between upper and lower body
    upper = by_cat.get("outerwear") or by_cat.get("tops") or by_cat.get("one_piece")
    lower = by_cat.get("bottoms") or by_cat.get("one_piece")
    if upper and lower and upper is not lower:
        diff = abs(_hex_lum(upper.primary_color_hex) - _hex_lum(lower.primary_color_hex))
        notes["contrast"] = diff
        if diff < 18 and _color_family(upper.primary_color) == _color_family(lower.primary_color):
            score += 2  # deliberate tone-on-tone
        elif diff > 60:
            score += 2  # clear contrast
    # Face-adjacent colour vs. skin undertone
    skin = profile.skin_tone or ""
    face = by_cat.get("tops") or by_cat.get("one_piece")
    if face:
        if "暖" in skin and "冷" in (face.color_temp or ""):
            score -= 1.5
        if "冷" in skin and "暖" in (face.color_temp or ""):
            score -= 1.5

    # --- Material texture contrast ---------------------------------------
    textures = {t for t in (_texture(g) for g in combo if g.category != "accessories") if t}
    notes["textures"] = textures
    if len(textures) >= 2:
        score += 3

    # --- Silhouette balance ----------------------------------------------
    top = by_cat.get("tops")
    bottom = by_cat.get("bottoms")
    if top and bottom:
        tf, bf = top.fit_type or "", bottom.fit_type or ""
        if "宽松" in tf and "宽松" in bf:
            score -= 3
        elif ("宽松" in tf and bf in ("修身", "高腰")) or ("修身" in tf or "短款" in tf) and ("宽松" in bf or "高腰" in bf):
            score += 2.5
    outer = by_cat.get("outerwear")
    if outer and top and "宽松" in (outer.fit_type or "") and (top.fit_type or "") in ("修身", "合身"):
        score += 1.5  # 外松内紧

    # --- Rain ------------------------------------------------------------
    if int(weather.get("rain_prob", 0) or 0) >= 40:
        for g in combo:
            text = f"{g.name}{g.material}{g.sub_category}"
            if g.category == "shoes" and ("麂皮" in text or g.primary_color in ("云朵纯白", "燕麦米白")):
                score -= 2
            if g.category == "bottoms" and ("阔腿" in text or "拖地" in text):
                score -= 1.5

    # --- Professional styling rules (proportion, 60-30-10, focal point, ...) ---
    from .styling_rules import evaluate

    r_delta, r_good, r_bad = evaluate(
        combo,
        {"occasion": occasion, "body_shape": profile.body_shape, "skin_tone": profile.skin_tone},
    )
    score += r_delta
    notes["rule_good"], notes["rule_bad"] = r_good, r_bad
    return score, notes


def diagnose_wardrobe_gaps(garments: List[Garment], weather: Dict[str, Any]) -> List[str]:
    """Human-readable notes on what the wardrobe is missing for tomorrow."""
    t_min = weather.get("temp_min", 13)
    t_max = weather.get("temp_max", 21)
    need_outer = (t_min + t_max) / 2 < 22 or (t_max - t_min) >= 7
    count = {c: 0 for c in ("tops", "outerwear", "bottoms", "one_piece", "shoes", "accessories")}
    for g in garments:
        count[g.category] = count.get(g.category, 0) + 1
    notes = []
    outers = [g for g in garments if g.category == "outerwear"]
    if need_outer and not outers and t_min < 16:
        notes.append(f"明天 {t_min}~{t_max}°C 建议穿外套，但衣橱里还没有外套类单品，推荐只能靠内搭保暖。")
    elif need_outer and outers and all((g.temp_min or 10) > t_min + 3 for g in outers):
        notes.append(f"明早最低 {t_min}°C，现有外套都偏薄（适宜下限 ≥{min(g.temp_min or 10 for g in outers)}°C）。")
    if count["bottoms"] < 2 and count["one_piece"] == 0:
        notes.append(f"下装只有 {count['bottoms']} 件，几套方案的下装会重复。")
    if count["shoes"] < 2:
        notes.append(f"鞋履只有 {count['shoes']} 双，几套方案的鞋会重复。")
    return notes


def _describe_colors(combo: List[Garment], notes: Dict[str, Any]) -> str:
    clothing = [g for g in combo if g.category not in ("shoes", "accessories")]
    main = list(dict.fromkeys(g.primary_color for g in clothing if g.primary_color))
    accents = [g for g in combo if g.category in ("shoes", "accessories")]
    accent_new = [
        g for g in accents
        if _color_family(g.primary_color) not in {_color_family(c.primary_color) for c in clothing}
    ]
    mode = notes.get("color_mode")
    fams = {_color_family(g.primary_color) for g in clothing}
    if len(fams) == 1:
        text = f"服装统一在{main[0]}一个色系里做同色系叠搭（Tone-on-Tone），干净有整体感"
    elif mode == "mix":
        text = f"以{'、'.join(main)}做冷暖小面积对比，主色控制在三色以内"
    elif fams <= _NEUTRAL_FAMILIES:
        text = f"{'、'.join(main)}都是无彩色/大地色，视觉安静耐看，重点落在面料质感上"
    else:
        text = f"以{'、'.join(main)}为主色，冷暖统一、过渡自然"
    contrast = notes.get("contrast")
    if contrast is not None and contrast > 60:
        text += "，上下深浅对比清晰，比例更利落"
    if accent_new:
        text += f"；{'、'.join(f'{g.name}的{g.primary_color}' for g in accent_new)}作为点缀色提亮全身"
    return text + "。"


def _look_title(i: int, combo: List[Garment], notes: Dict[str, Any]) -> Tuple[str, str]:
    colors = list(dict.fromkeys(g.primary_color for g in combo if g.category not in ("shoes", "accessories")))[:2]
    mode = notes.get("color_mode")
    theme = {
        "warm": "暖调同色系叠搭",
        "cool": "清冷智性配色",
        "mix": "冷暖小面积撞色",
        "neutral": "无彩色极简",
    }.get(mode, "都市极简")
    title = f"Look {i + 1:02d} · {' × '.join(colors)} · {theme}"
    textures = notes.get("textures") or set()
    tex_cn = {"soft": "软糯", "structured": "挺括", "drape": "垂坠"}
    sub = (
        f"{'与'.join(tex_cn[t] for t in textures)}的材质对比"
        if len(textures) >= 2
        else "单一质感的利落造型"
    )
    return title, sub


def _garment_line(g: Garment) -> str:
    return (
        f"{g.name}（{g.sub_category or g.category}，{g.primary_color}，{g.material}，{g.fit_type}，"
        f"适温{g.temp_min if g.temp_min is not None else '?'}~{g.temp_max if g.temp_max is not None else '?'}°C，"
        f"风格:{'/'.join(_strip_tag(t) for t in (g.style_tags or []))}）"
    )


async def _llm_pick_and_write(
    candidates: List[Dict[str, Any]],
    garment_map: Dict[int, Garment],
    profile: UserProfile,
    weather: Dict[str, Any],
    occasion: str,
    mood: str,
    settings: AISettings,
    swap_pool: Optional[List[Garment]] = None,
    rescore=None,
    preferences: Optional[Dict[str, Any]] = None,
    must_include_ids: Optional[List[int]] = None,
) -> List[Dict[str, Any]]:
    t_min, t_max = weather.get("temp_min", 13), weather.get("temp_max", 21)
    taste = ""
    if preferences and (preferences.get("liked_names") or preferences.get("disliked_names")):
        taste = "\n【用户过往反馈】"
        if preferences.get("liked_names"):
            taste += f"常穿/点赞过：{'、'.join(preferences['liked_names'])}；"
        if preferences.get("disliked_names"):
            taste += f"否掉/换掉过：{'、'.join(preferences['disliked_names'])}；"
        taste += "同等条件下优先贴合这些偏好。"
    lines = []
    for idx, c in enumerate(candidates, 1):
        items = "；".join(f"[{gid}]" + _garment_line(garment_map[gid]) for gid in c["garment_ids"])
        good = "；".join(c.get("rule_good", [])[:4]) or "无"
        bad = "；".join(c.get("rule_bad", [])[:4]) or "无"
        lines.append(f"C{idx}（规则评分 {c['rule_score']}）：{items}\n    ✓ {good}\n    ✗ {bad}")
    pool_lines = [f"[{g.id}]" + _garment_line(g) for g in (swap_pool or [])]

    want = 3
    free_ok = rescore is not None and bool(swap_pool)
    system_prompt = (
        "你是国际时装杂志的造型总监。系统已按气温和造型规则从用户衣橱筛出候选搭配，"
        "并标出了每套满足（✓）和违反（✗）的专业法则。请按下面的评审清单逐项审查，挑出最好的方案，"
        "必要时从「可替换单品池」换掉一件来修正问题，再写造型解析。"
        + ("规则候选偏保守；你还应该用「可替换单品池」里的单品自由组合至少一套有明确主题、"
           "有新意的搭配（比如一个亮点色、意想不到的材质或风格混搭），但仍要符合天气和场合。气温提示：外套早晚穿、中午可脱，所以外套里面的内搭要适合白天最高温，不要在外套里再穿很厚的毛衣。"
           if free_ok else "")
        + "\n"
        "【评审清单】\n"
        "1. 比例：上下身是否接近 1:2（短上衣/高腰下装/塞衣角），避免 1:1 平分；宽松与合身是否搭配\n"
        "2. 配色：是否有明确主色（约六成）+ 辅色（约三成）+ 点缀（约一成）；鞋包是否与服装呼应\n"
        "3. 焦点：全身是否只有一个视觉焦点（亮色、图案或特殊廓形），全基础款是否需要点睛\n"
        "4. 第三件单品：上下装之外是否有外套、马甲、围巾或包完善造型\n"
        "5. 正式度：单品之间正式程度是否一致，是否契合场合\n"
        "6. 质感：面料软硬、哑光与光泽是否有对比\n"
        "7. 身形与肤色：是否扬长避短，靠近脸部的颜色是否衬肤色\n"
        "只能使用候选和替换池里列出的单品（用方括号里的 ID），不得提及其他衣物。只返回 JSON 数组。"
    )
    user_prompt = f"""【用户】{profile.gender_style}，{profile.height_cm}cm/{profile.weight_kg}kg，{profile.body_shape}（{profile.body_notes}），肤色：{profile.skin_tone}
偏好风格：{'、'.join(profile.preferred_styles or [])}；避雷：{profile.avoid_elements}
【明天】{weather.get('city', '')} {weather.get('weather_desc', '')} {t_min}~{t_max}°C{_feels_note(weather, profile, preferences)}，降水 {weather.get('rain_prob', 0)}%
场合：{occasion}；心情/要求：{mood or '无特别要求'}{taste}

【候选搭配】
{chr(10).join(lines)}

【可替换单品池】（均适合明天气温）
{chr(10).join(pool_lines) or '无'}

请给出 {want} 套互不相同的方案（优先贴合场合与心情，其次参考规则评分），按推荐顺序返回。
{"前 2 项从候选里选（写 candidate）；第 3 项必须是你的自由搭配：不写 candidate，用 items 列出单品ID（一件上衣+一件下装或一件连衣裙，可加外套、鞋，每个品类最多一件，配饰最多两件），且至少有 2 件单品和任何一套候选都不同，不要照抄候选。" if free_ok else ""}
[
  {{
    "candidate": "C编号"（自由搭配时省略）,
    "items": [自由搭配时的单品ID列表，否则省略],
    "theme": "自由搭配时用一句话说明创意主题，否则省略",
    "review": "按清单指出这套最主要的 1-2 个问题（没有问题写「无」）",
    "swap": {{"out": 要换掉的单品ID, "in": 替换池里同品类单品ID}} 或 null（只在能明显改善时才换）,
    "title": "Look 0N · 6-14字杂志感标题",
    "subtitle": "一句话灵感（20字内）",
    "styling_reason": "60-90字：只谈这套里的单品，从配色与材质角度说明为什么好看、为什么适合{occasion}",
    "proportion_analysis": "40-60字：结合{profile.height_cm}cm、{profile.body_shape}说明如何修饰比例",
    "styling_tips": "30-50字：具体穿法，如塞衣角、袖口；只有候选里有外套时才谈外套穿脱",
    "fit_score": 1到10的整数，表示与场合心情的契合度
  }}
]"""
    raw = await call_llm(system_prompt, user_prompt, settings)
    if not raw:
        return []
    try:
        data = _extract_json_block(raw)
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get("outfits") or data.get("looks") or [data]
    if not isinstance(data, list):
        return []

    looks: List[Dict[str, Any]] = []
    used = set()
    best_rule = candidates[0]["rule_score"]
    best_pen = min(c.get("temp_penalty", 0) for c in candidates)
    pool_ids = {g.id for g in (swap_pool or [])} | {i for c in candidates for i in c["garment_ids"]}
    seen_sets = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        if not item.get("candidate") and isinstance(item.get("items"), list):
            # the model sometimes restates a candidate as an item list: treat it as that pick
            try:
                as_set = frozenset(int(v.get("id") if isinstance(v, dict) else v) for v in item["items"])
            except (TypeError, ValueError):
                as_set = frozenset()
            same = next((i for i, c in enumerate(candidates) if frozenset(c["garment_ids"]) == as_set), None)
            if same is not None:
                item = {**item, "candidate": f"C{same + 1}"}
        if free_ok and not item.get("candidate") and isinstance(item.get("items"), list):
            look = _accept_free_look(item, garment_map, pool_ids, rescore, best_rule, best_pen,
                                     must_include_ids or [], seen_sets | {frozenset(c["garment_ids"]) for c in candidates})
            if look:
                seen_sets.add(frozenset(look["garment_ids"]))
                looks.append(look)
                if len(looks) >= 3:
                    break
            continue
        m = re.search(r"\d+", str(item.get("candidate", "")))
        if not m:
            continue
        idx = int(m.group()) - 1
        if not (0 <= idx < len(candidates)) or idx in used:
            continue
        cand = candidates[idx]
        used.add(idx)
        look = dict(cand)  # rule copy is the fallback for any missing field
        look["review"] = str(item.get("review") or "")
        swap = item.get("swap")
        if isinstance(swap, dict) and rescore is not None:
            try:
                def _one(v):
                    return int(v[0] if isinstance(v, list) and v else v)

                out_id, in_id = _one(swap.get("out")), _one(swap.get("in"))
            except (TypeError, ValueError):
                out_id = in_id = -1
            ids = list(cand["garment_ids"])
            if (
                out_id in ids and in_id in garment_map and in_id not in ids
                and garment_map[out_id].category == garment_map[in_id].category
            ):
                new_ids = [in_id if g == out_id else g for g in ids]
                res = rescore(new_ids)
                # accept only if it doesn't trade warmth or overall quality for the LLM's taste
                if res and res[1] <= cand.get("temp_penalty", 0) + 2 and res[0] >= cand["rule_score"] - 3 \
                        and frozenset(new_ids) not in seen_sets:
                    look["garment_ids"] = new_ids
                    look["rule_score"] = round(res[0], 1)
                    look["swapped"] = {"out": out_id, "in": in_id}
        for k in ("title", "subtitle", "styling_reason", "proportion_analysis", "styling_tips"):
            v = item.get(k)
            if isinstance(v, str) and v.strip() and "C" + str(idx + 1) not in v:
                look[k] = v.strip()
        if not str(look["title"]).startswith("Look"):
            look["title"] = f"Look {len(looks) + 1:02d} · {look['title']}"
        try:
            fit = max(1, min(10, int(item.get("fit_score", 8))))
        except (TypeError, ValueError):
            fit = 8
        # Blend rule quality (hard constraints) with LLM fit (occasion/mood)
        look["aesthetic_score"] = int(max(80, min(98, 90 - (best_rule - cand["rule_score"]) * 0.5 + (fit - 7) * 2)))
        if frozenset(look["garment_ids"]) in seen_sets:
            continue
        seen_sets.add(frozenset(look["garment_ids"]))
        looks.append(look)
        if len(looks) >= 3:
            break

    # Renumber titles in final order
    for i, look in enumerate(looks):
        look["title"] = re.sub(r"^Look\s*[\dNn]+", f"Look {i + 1:02d}", look["title"])
    return looks


def _learned_item_bonus(preferences: Optional[Dict[str, Any]], garment_id: int, occasion: str = "") -> float:
    prefs = preferences or {}
    bonus = 2.5 * (prefs.get("item") or {}).get(garment_id, 0.0)
    # "not right for this occasion" only counts against the piece for that occasion
    bonus += 2.5 * (prefs.get("occasion_item") or {}).get((occasion, garment_id), 0.0)
    # FashionCLIP: closeness to the preferred styles and to liked items (0 when unavailable)
    bonus += ((prefs.get("style") or {}).get("item") or {}).get(garment_id, 0.0)
    # one cap over all learned signals together: stacked "liked" bonuses made a few
    # favourites win every look regardless of weather or occasion
    bonus = max(-6.0, min(3.0, bonus))
    # items shown in many recent proposals lose a little, so the same piece doesn't dominate
    bonus -= 1.2 * min(4, (prefs.get("recent_items") or {}).get(garment_id, 0))
    return bonus


def _learned_pair_bonus(preferences: Optional[Dict[str, Any]], ids: List[int]) -> float:
    prefs = preferences or {}
    # pair feedback sums over every pair in the look (up to ~10), so cap the total
    learned = max(-6.0, min(10.0, 1.5 * pair_score((prefs.get("pair") or {}), ids)))
    return learned + style_embed.pair_bonus(prefs.get("style"), ids)


def _accent_count(combo: List[Garment]) -> int:
    """Coloured families in the look; denim blue counts as a neutral here."""
    return len({_color_family(g.primary_color) for g in combo
                if g.category != "accessories" and not any(k in (g.name or "") for k in ("牛仔", "丹宁"))}
               - _NEUTRAL_FAMILIES)


def _rule_based_aesthetic_looks(
    garments: List[Garment],
    profile: UserProfile,
    weather: Dict[str, Any],
    occasion: str,
    mood: str,
    must_include_ids: List[int],
    wake_up_idle: bool,
    recent_worn_ids: List[int],
    need_outerwear: bool,
    max_looks: int = 3,
    max_gap: float = 15,
    preferences: Optional[Dict[str, Any]] = None,
    seed: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Offline engine: enumerate top+bottom(/one-piece)+outer+shoes(+accessory)
    combinations, score each on temperature fit, colour harmony, texture
    contrast, silhouette balance and personal preference, then pick 3
    high-scoring looks that differ from each other.
    """
    t_min = float(weather.get("temp_min", 13))
    t_max = float(weather.get("temp_max", 21))
    targets = _weather_targets(weather, profile, preferences)

    item_scores = {
        g.id: _item_pref_score(g, profile, occasion, mood, must_include_ids, wake_up_idle, recent_worn_ids)
        + _learned_item_bonus(preferences, g.id, occasion)
        for g in garments
    }

    def best_case_penalty(g: Garment) -> float:
        if g.category == "outerwear":
            return _temp_penalty(g, targets["outer"])
        if g.category in _BASE_CATS:
            return min(
                _temp_penalty(g, targets["base_with_outer"]),
                _temp_penalty(g, targets["base_alone"]) + 0.7 * _temp_penalty(g, targets["base_with_outer"]),
            )
        return _temp_penalty(g, targets["other"])

    rng = random.Random(seed)

    def pool(cat: str, k: int = 8, explore: int = 4) -> List[Garment]:
        items = [g for g in garments if g.category == cat]
        fit = [g for g in items if best_case_penalty(g) <= 6 or g.id in must_include_ids]
        items = fit or items  # never empty a category just because of weather
        items.sort(key=lambda g: (-(item_scores[g.id] - 2.5 * best_case_penalty(g)), g.id))
        head, rest = items[:k], items[k:]
        # plus a few random weather-appropriate pieces, so the rest of the wardrobe gets a chance
        return head + rng.sample(rest, min(explore, len(rest)))

    # top-scored head + random explore picks; sizes keep enumeration ~25k combos
    tops, bottoms, onepieces = pool("tops", 6, 3), pool("bottoms", 6, 3), pool("one_piece", 4, 2)
    outers, shoes, accs = pool("outerwear", 5, 2), pool("shoes", 4, 2), pool("accessories", 3, 2)

    # Hero pieces: a few weather-appropriate items that rarely get the spotlight
    # (coloured, little worn, not shown lately, still on-style). One look is built
    # around one of them so every set of three has a clear, non-default focal piece.
    pools = {"tops": tops, "bottoms": bottoms, "one_piece": onepieces, "outerwear": outers, "shoes": shoes}
    recent = (preferences or {}).get("recent_items") or {}
    # learned colour appetite: 0 = neutral-only taste, 1 = default, up to 1.5 = loves colour
    accent_scale = max(0.0, min(1.5, 1.0 + float((preferences or {}).get("accent_pref", 0.0))))
    style_item = ((preferences or {}).get("style") or {}).get("item") or {}

    def hero_weight(g: Garment) -> float:
        w = 1.0
        if _color_family(g.primary_color) not in _NEUTRAL_FAMILIES:
            w += 2.0 * accent_scale
        w += 1.5 / (1 + (g.wear_count or 0))
        w += max(0.0, style_item.get(g.id, 0.0))
        return w / (1 + recent.get(g.id, 0))

    hero_cands = [g for g in garments if g.category in pools and best_case_penalty(g) <= 3
                  and g.id not in must_include_ids and item_scores[g.id] > -4]
    heroes: List[Garment] = []
    while hero_cands and len(heroes) < 3:
        g = rng.choices(hero_cands, weights=[hero_weight(x) for x in hero_cands])[0]
        hero_cands.remove(g)
        heroes.append(g)
        if g not in pools[g.category]:
            pools[g.category].append(g)
    hero_ids = {g.id for g in heroes}

    bases: List[List[Garment]] = [[t, b] for t in tops for b in bottoms] + [[o] for o in onepieces]
    if not bases:
        bases = [[t] for t in tops] + [[b] for b in bottoms]
    outer_opts: List[Optional[Garment]] = [None] + outers
    shoe_opts: List[Optional[Garment]] = shoes or [None]
    acc_opts: List[Optional[Garment]] = [None] + accs

    must_set = set(must_include_ids)
    scored: List[Tuple[float, List[Garment], Dict[str, Any]]] = []
    for base, outer, shoe in itertools.product(bases, outer_opts, shoe_opts):
        core = base + [x for x in (outer, shoe) if x is not None]
        best = None
        for acc in acc_opts:
            combo = core + ([acc] if acc is not None else [])
            sc, notes = _score_combo(combo, item_scores, targets, need_outerwear, profile, weather, occasion)
            sc += _learned_pair_bonus(preferences, [g.id for g in combo])
            if best is None or sc > best[0]:
                best = (sc, combo, notes)
        if best:
            scored.append(best + (core,))

    if must_set:
        with_must = [x for x in scored if must_set <= {g.id for g in x[1]}]
        scored = with_must or scored

    scored.sort(key=lambda x: -x[0])
    if not scored:
        return []

    # Greedy diverse pick: penalise reusing items from already chosen looks
    def clothing_key(combo: List[Garment]) -> frozenset:
        return frozenset(g.id for g in combo if g.category != "accessories")

    jitter = 0.0 if seed == 0 else 5.0
    chosen: List[Tuple[float, List[Garment], Dict[str, Any]]] = []
    hero_slot = 1 if hero_ids else -1  # the second look features a hero piece
    used: Dict[int, int] = {}
    seen_sets = set()
    best_raw = scored[0][0]
    for _ in range(max_looks):
        best_item, best_adj = None, None
        for sc, combo, notes, core in scored:
            # A look that only swaps the bag isn't a new look; a look far below
            # the best (e.g. no coat at 5°C) isn't worth showing.
            key = clothing_key(combo)
            # a look that only swaps the bag or the shoes isn't a new look either
            if any(len(key - k) < 2 for k in seen_sets) or (chosen and sc < best_raw - max_gap):
                continue
            reuse = sum(used.get(g.id, 0) for g in core if g.id not in must_set)
            adj = sc - 7 * reuse
            if len(chosen) == hero_slot and any(g.id in hero_ids for g in core):
                adj += 10
            if len(chosen) == 2 and _accent_count(combo) == 1:
                adj += 6 * accent_scale  # third look: neutral base + one coloured focal piece
            adj += rng.uniform(0, jitter)  # near-ties are broken differently each time
            if best_adj is None or adj > best_adj:
                best_item, best_adj = (sc, combo, notes, core), adj
        if best_item is None:
            break
        # Re-pick the accessory for the chosen look so one bag doesn't ride along every time
        sc0, _, _, core = best_item
        best_acc = None
        for acc in acc_opts:
            combo = core + ([acc] if acc is not None else [])
            sc, notes = _score_combo(combo, item_scores, targets, need_outerwear, profile, weather, occasion)
            sc += _learned_pair_bonus(preferences, [g.id for g in combo])
            adj = sc - (7 * used.get(acc.id, 0) if acc is not None and acc.id not in must_set else 0)
            if best_acc is None or adj > best_acc[0]:
                best_acc = (adj, (sc, combo, notes))
        best_item = best_acc[1]
        chosen.append(best_item)
        seen_sets.add(clothing_key(best_item[1]))
        for g in best_item[1]:
            used[g.id] = used.get(g.id, 0) + 1

    top_score = chosen[0][0]
    looks = []
    for i, (sc, combo, notes) in enumerate(chosen):
        by_cat = {g.category: g for g in combo}
        color_reason = _describe_colors(combo, notes)
        title, sub = _look_title(i, combo, notes)

        parts = [color_reason]
        if notes.get("echo"):
            parts.append(f"{'、'.join(g.name for g in notes['echo'])}与服装色彩呼应，让全身更完整。")
        mats = [g.material for g in combo if g.material and g.category != "accessories"]
        if len(notes.get("textures") or ()) >= 2 and len(mats) >= 2:
            parts.append(f"{'与'.join(mats[:3])}形成软硬对比的材质层次。")

        top_item = by_cat.get("tops") or by_cat.get("one_piece")
        bottom_item = by_cat.get("bottoms")
        outer_item = by_cat.get("outerwear")

        prop = f"针对你 {profile.height_cm}cm、{profile.body_shape} 的身形，"
        if bottom_item and "高腰" in (bottom_item.fit_type or ""):
            prop += f"{bottom_item.name}的高腰剪裁能抬高视觉腰线；"
        elif bottom_item:
            prop += f"{bottom_item.name}（{bottom_item.fit_type}）稳住下半身线条；"
        if outer_item and "宽松" in (outer_item.fit_type or ""):
            prop += "宽松外套搭配合身内搭，形成「外松内紧」的层次。"
        elif top_item:
            prop += f"{top_item.name}（{top_item.fit_type}）保持上半身利落。"

        tips = []
        if top_item and bottom_item:
            tips.append(f"{top_item.name}前侧下摆微塞进腰头，露出腰线")
        if outer_item:
            tips.append(f"早晚 {int(t_min)}°C 穿上{outer_item.name}，中午 {int(t_max)}°C 可脱下拿在手上")
        elif need_outerwear and targets["outer"] < 16:
            if any(g.category == "outerwear" for g in garments):
                tips.append(f"明早只有 {int(t_min)}°C，这套没有外套，出门建议再加一件外套或围巾")
            else:
                tips.append(f"明早只有 {int(t_min)}°C，衣橱里没有合适外套，出门可加一条围巾")
        if int(weather.get("rain_prob", 0) or 0) >= 40:
            tips.append("明天可能下雨，注意避开积水，浅色鞋可提前做防水")

        # Map raw score to a readable 85-98 range, best look first
        aesthetic = int(max(85, min(98, 97 - (top_score - sc) * 0.6)))
        looks.append(
            {
                "title": title,
                "subtitle": f"{sub} · 适配明日 {int(t_min)}~{int(t_max)}°C {occasion}",
                "garment_ids": [g.id for g in combo],
                "styling_reason": "".join(parts),
                "proportion_analysis": prop,
                "styling_tips": "；".join(tips) + "。",
                "aesthetic_score": aesthetic,
                "rule_score": round(sc, 1),
                "rule_good": notes.get("rule_good", []),
                "rule_bad": notes.get("rule_bad", []),
                "temp_penalty": round(notes.get("temp_penalty", 0), 1),
            }
        )
    return looks


async def refine_outfit_conversational(
    outfit: Outfit,
    instruction: str,
    all_garments: List[Garment],
    profile: UserProfile,
    settings: AISettings,
) -> Dict[str, Any]:
    """
    Conversational refinement for an existing outfit ("换双运动鞋", "冷一点加件外套", "换条深色裤子").
    """
    garment_map = {g.id: g for g in all_garments}
    current_ids = [gid for gid in (outfit.garment_ids or []) if gid in garment_map]
    current_items = [garment_map[gid] for gid in current_ids]
    all_garments = filter_garments_by_gender(
        all_garments, resolve_profile_gender(profile), must_include_ids=current_ids
    )

    catalog_text = "\n".join(
        [
            f"- ID:{g.id} | 品类:{g.category}({g.sub_category}) | 名称:{g.name} | 颜色:{g.primary_color}({g.color_temp}) | 版型:{g.fit_type}"
            for g in all_garments
        ]
    )

    system_prompt = (
        "你是用户的专属私人造型师。用户正在针对当前推荐的一套穿搭提出微调要求。"
        "请从衣橱单品库中替换或增减对应单品，并返回更新后的 JSON 对象。"
    )
    user_prompt = f"""
当前穿搭包含的单品ID：{current_ids}（{', '.join(g.name for g in current_items)}）
用户的微调指令：「{instruction}」

衣橱全部可用单品：
{catalog_text}

请返回合法 JSON：
{{
  "garment_ids": [更新后的单品ID列表],
  "reply": "以温柔专业的造型师口吻告诉用户做了什么调整，以及为什么新单品很搭（60字内）",
  "styling_reason": "更新后的色彩与材质审美解析",
  "styling_tips": "更新后的穿法细节小贴士"
}}
"""
    raw = await call_llm(system_prompt, user_prompt, settings)
    new_ids: Optional[List[int]] = None
    reply_msg = ""
    new_reason = outfit.styling_reason
    new_tips = outfit.styling_tips

    if raw:
        try:
            data = _extract_json_block(raw)
            cand_ids = list(dict.fromkeys(int(x) for x in data.get("garment_ids", []) if int(x) in garment_map))
            cats = [garment_map[i].category for i in cand_ids]
            complete = bool(set(cats) & {"tops", "one_piece"}) and bool(set(cats) & {"bottoms", "one_piece"})
            one_per_slot = all(cats.count(c) <= 1 for c in ("tops", "bottoms", "outerwear", "shoes"))
            if len(cand_ids) >= 2 and complete and one_per_slot:
                new_ids = cand_ids
                reply_msg = data.get("reply", "已为你调整搭配单品。")
                new_reason = data.get("styling_reason", new_reason)
                new_tips = data.get("styling_tips", new_tips)
        except Exception:
            pass

    if not new_ids:
        # Smart deterministic swap based on user's natural language instruction
        inst = instruction.lower()
        target_cat = None
        if any(k in inst for k in ["鞋", "靴", "运动鞋", "乐福", "平底"]):
            target_cat = "shoes"
        elif any(k in inst for k in ["裤", "裙", "下装", "牛仔", "西装裤"]):
            target_cat = "bottoms"
        elif any(k in inst for k in ["外套", "风衣", "西装", "大衣", "冷", "保暖"]):
            target_cat = "outerwear"
        elif any(k in inst for k in ["包", "配饰", "帽", "围巾"]):
            target_cat = "accessories"
        elif any(k in inst for k in ["上衣", "内搭", "衬衫", "针织", "毛衣", "t恤"]):
            target_cat = "tops"

        updated_items = list(current_items)
        swapped_in: Optional[Garment] = None

        if target_cat:
            candidates = [
                g for g in all_garments if g.category == target_cat and g.id not in current_ids
            ]
            # Score candidates by keyword & character overlap with user's instruction
            best_score = -1
            for c in candidates:
                score = 0
                c_text = f"{c.name} {c.sub_category} {c.primary_color} {c.material} {c.fit_type}".lower()
                for token in [c.primary_color.lower(), c.sub_category.lower(), c.fit_type.lower()]:
                    if token and token in inst:
                        score += 10
                for ch in inst:
                    if ch in c_text and ch not in "换件双条把成更的加一点":
                        score += 1
                if score > best_score:
                    best_score = score
                    swapped_in = c

        if swapped_in:
            replaced = False
            for idx, item in enumerate(updated_items):
                if item.category == swapped_in.category:
                    updated_items[idx] = swapped_in
                    replaced = True
                    break
            if not replaced:
                updated_items.append(swapped_in)

            new_ids = [g.id for g in updated_items]
            _, new_reason = _score_color_harmony(updated_items)
            reply_msg = (
                f"已根据你的要求「{instruction}」，为你换上了【{swapped_in.name}】（{swapped_in.primary_color}）。"
                f"它的{swapped_in.material}质感与整套造型的色调非常融洽！"
            )
        else:
            # Try swapping any alternative item not in current_ids
            alt = next((g for g in all_garments if g.id not in current_ids), None)
            if alt:
                updated_items = [
                    alt if g.category == alt.category else g for g in updated_items
                ]
                if alt not in updated_items:
                    updated_items.append(alt)
                new_ids = [g.id for g in updated_items]
                reply_msg = f"已结合你的想法「{instruction}」，用【{alt.name}】进行了造型焕新，整体层次感更加丰富。"
            else:
                new_ids = current_ids
                reply_msg = f"已记录你的搭配偏好「{instruction}」，建议在穿法上通过挽袖口或调整塞衣角比例来强化这一风格。"

    selected_garments = [garment_map[gid] for gid in new_ids if gid in garment_map]
    new_layout = build_lookbook_canvas_layout(selected_garments)
    new_palette = []
    seen = set()
    for g in selected_garments:
        if g.primary_color_hex and g.primary_color_hex not in seen:
            seen.add(g.primary_color_hex)
            new_palette.append({"name": g.primary_color, "hex": g.primary_color_hex})

    return {
        "garment_ids": new_ids,
        "canvas_layout": new_layout,
        "color_palette": new_palette,
        "styling_reason": new_reason,
        "styling_tips": new_tips,
        "reply": reply_msg,
    }


async def generate_tryon_visual(
    outfit: Outfit,
    garments: List[Garment],
    profile: UserProfile,
    settings: AISettings,
) -> Dict[str, Any]:
    """
    Generate a Virtual Try-On / Editorial Lookbook Poster image.
    1. If cloud image generation model is configured and reachable, attempts cloud synthesis.
    2. Always guarantees a high-resolution Editorial Lookbook & Body Silhouette Composite Poster saved to `/images/tryons/`.
    """
    uid = uuid.uuid4().hex[:10]
    out_filename = f"tryon_{outfit.id}_{uid}.png"
    out_path = IMAGES_DIR / "tryons" / out_filename

    # read the ORM attributes here (on the request's thread), then composite in a worker thread:
    # decoding, resizing and PNG-optimising take seconds and would stall every other request
    body_photos = list(profile.body_photos or [])
    layout = list(outfit.canvas_layout or build_lookbook_canvas_layout(garments))
    palette = list(outfit.color_palette or [])
    await asyncio.to_thread(_render_tryon_poster, out_path, body_photos, layout, palette)

    rel_url = own_image(f"/images/tryons/{out_filename}")
    return {
        "tryon_image_path": rel_url,
        "mode": "editorial_composite_studio",
        "message": "已为你生成高清画报级上身比例与单品叠穿预览图",
    }


def _image_file(url: str):
    """Disk path of an '/images/...' url, or None (outside the images folder, hidden or missing)."""
    if not isinstance(url, str) or not url.startswith("/images/"):
        return None
    return resolve_image(url[len("/images/"):])


def _num(v: Any, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _render_tryon_poster(out_path, body_photos: List[Dict[str, Any]], layout: List[Dict[str, Any]],
                         palette: List[Dict[str, Any]]) -> None:
    # Create a 900x1200 Editorial Magazine Try-On & Lookbook Composite Poster
    poster = Image.new("RGBA", (900, 1200), (250, 248, 245, 255))
    draw = ImageDraw.Draw(poster)

    # Subtle gallery frame lines
    draw.rectangle([28, 28, 872, 1172], outline=(224, 219, 210, 255), width=2)
    draw.rectangle([36, 36, 864, 1164], outline=(236, 232, 224, 255), width=1)

    # Soft editorial backdrop panel
    draw.rectangle([60, 110, 840, 1020], fill=(243, 240, 234, 255))

    # If user uploaded a full-body photo, place it on the left panel as reference figure
    left_offset = 0
    if body_photos:
        try:
            photo_disk = _image_file(body_photos[0].get("url", ""))
            if photo_disk:
                b_img = Image.open(photo_disk).convert("RGBA")
                b_img.thumbnail((340, 820), Image.Resampling.LANCZOS)
                bx = 85 + (340 - b_img.width) // 2
                by = 150 + (820 - b_img.height) // 2
                poster.alpha_composite(b_img, (bx, by))
                left_offset = 320
        except Exception:
            left_offset = 0

    # Render each garment from the outfit onto the editorial silhouette / lookbook stage
    items = [x for x in layout if isinstance(x, dict)]
    sorted_layout = sorted(items, key=lambda x: _num(x.get("z_index"), 1))

    for item in sorted_layout:
        img_url = item.get("image_url", "")
        if not img_url:
            continue
        disk_path = _image_file(img_url)  # only real files under data/images (no ../ tricks)
        if not disk_path:
            continue
        try:
            g_img = Image.open(disk_path).convert("RGBA")
            scale = float(item.get("scale", 1.0))
            target_w = int(280 * scale * (0.78 if left_offset else 1.05))
            target_h = int(320 * scale * (0.78 if left_offset else 1.05))
            g_img.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)

            rot = float(item.get("rotation", 0))
            if abs(rot) > 0.5:
                g_img = g_img.rotate(rot, expand=True, resample=Image.Resampling.BICUBIC)

            px = int(item.get("x", 180) * (0.75 if left_offset else 1.15)) + (left_offset or 60)
            py = int(item.get("y", 100) * 1.15) + 120
            px = max(65, min(830 - g_img.width, px))
            py = max(115, min(1010 - g_img.height, py))
            poster.alpha_composite(g_img, (px, py))
        except Exception:
            continue

    # Draw color palette swatches at bottom
    sx = 70
    for sw in palette[:5]:
        hex_val = sw.get("hex", "#D8D2C7").lstrip("#")
        try:
            rgb = tuple(int(hex_val[i : i + 2], 16) for i in (0, 2, 4))
        except Exception:
            rgb = (216, 210, 199)
        draw.ellipse([sx, 1055, sx + 36, 1091], fill=(*rgb, 255), outline=(200, 195, 188, 255), width=2)
        sx += 50

    poster.convert("RGB").save(out_path, format="PNG", optimize=True)
