"""
Virtual try-on: dress a base model photo in an outfit's garments with a
multi-reference image-generation model (Seedream / Qwen image edit / Gemini).

Flow
1. A base model image is chosen once (the user's full-body photo, or a virtual
   model generated from the body profile) and reused for every outfit, so
   results are comparable.
2. For an outfit, the model image plus each garment's cutout go to the provider
   with a prompt built from the garments' tags, in layering order. Providers
   that take few reference images get one numbered garment board instead.
3. The result is parsed with the local human parser; missing garments or clearly
   wrong colours trigger one retry, and remaining problems are returned as warnings.
4. Results are cached by (model image, provider, model, garment ids, prompt version).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..database import BASE_DIR, IMAGES_DIR
from .image_access import own_image
from ..models import Garment, TryOnSettings, UserProfile

PROMPT_VERSION = "v3"
OUT_W, OUT_H = 1536, 2048  # 3:4
# Seedream 5.x bills above 2.61M output pixels at a higher tier; 1344x1792 (2.41M, 3:4) stays below it.
ARK_V5_SIZE = "1344x1792"
TIMEOUT = httpx.Timeout(150.0, connect=15.0)

PRESETS: List[Dict[str, Any]] = [
    {
        "id": "ark",
        "name": "火山方舟 · 豆包 Seedream（推荐）",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seedream-5-0-flash-260915",
        "max_refs": 10,
        "desc": "国内直连，最多 10 张参考图，整套单品可逐张传入。默认 5.0 flash：参考图免费、0.12 元/张，性价比最高；也可填 doubao-seedream-4-0-260415（0.20 元/张）或 doubao-seedream-5-5-261028。",
    },
    {
        "id": "dashscope",
        "name": "阿里云百炼 · 千问图像编辑",
        "base_url": "https://dashscope.aliyuncs.com/api/v1",
        "model": "qwen-image-2.0-pro",
        "max_refs": 3,
        "desc": "国内直连，最多 3 张参考图，单品会先拼成一张编号拼图再传入。",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter · Gemini 图像模型",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "google/gemini-2.5-flash-image",
        "max_refs": 3,
        "desc": "一个 Key 调用海外模型；需要能访问 openrouter.ai。",
    },
    {
        "id": "gemini",
        "name": "Google Gemini 官方接口",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "model": "gemini-nano-banana-2.1",
        "max_refs": 10,
        "desc": "Google AI Studio 的 Key；需要能访问 Google。",
    },
]
_PRESET_BY_ID = {p["id"]: p for p in PRESETS}

LAYER_ORDER = {"one_piece": 0, "tops": 1, "bottoms": 2, "outerwear": 3, "shoes": 4, "accessories": 5}
CAT_CN = {
    "tops": "上衣", "outerwear": "外套", "bottoms": "下装",
    "one_piece": "连衣裙/连体", "shoes": "鞋", "accessories": "配饰",
}


def _is_seedream_v4(model: str) -> bool:
    return "seedream-4" in (model or "")


def ark_size(model: str) -> str:
    return f"{OUT_W}x{OUT_H}" if _is_seedream_v4(model) else ARK_V5_SIZE


# yuan per generated image, by model-id prefix (Volcengine list prices); unknown -> None
_PRICES = [("doubao-seedream-5-0-flash", 0.12), ("doubao-seedream-4-0", 0.20)]


def price_per_image(model: str) -> Optional[float]:
    return next((p for prefix, p in _PRICES if (model or "").startswith(prefix)), None)


_SEM: Optional[asyncio.Semaphore] = None


def _semaphore() -> asyncio.Semaphore:
    """At most 3 provider calls at a time (batch try-on), created on the running loop."""
    global _SEM
    if _SEM is None:
        _SEM = asyncio.Semaphore(3)
    return _SEM


class TryOnError(Exception):
    """Error with a message that can be shown to the user as-is."""


class ContentFilterError(TryOnError):
    """The provider's copyright / content moderation refused the request or its output."""


_FILTER_HINTS = ("copyright", "sensitive", "content_filter", "contentfilter", "moderation",
                 "inappropriate", "data_inspection_failed", "safety")


def _is_content_filter(text: str) -> bool:
    t = text.lower().replace(" ", "")
    return any(h.replace(" ", "") in t for h in _FILTER_HINTS)


# ---------------------------------------------------------------- images

def _disk_path(url: str):
    return BASE_DIR / "data" / (url or "").lstrip("/")


def _open_rgba(url: str) -> Optional[Image.Image]:
    p = _disk_path(url)
    if not url or not p.exists():
        return None
    return ImageOps.exif_transpose(Image.open(p)).convert("RGBA")


def _on_white(img: Image.Image, max_side: int) -> Image.Image:
    img = img.copy()
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
    bg.alpha_composite(img)
    return bg.convert("RGB")


def _data_uri(img: Image.Image, fmt: str = "JPEG") -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format=fmt, quality=92)
    mime = "image/jpeg" if fmt == "JPEG" else "image/png"
    return f"data:{mime};base64,{base64.b64encode(buf.getvalue()).decode()}"


def _pad_to_aspect(img: Image.Image, w_ratio: int = 3, h_ratio: int = 4) -> Image.Image:
    """Pad (never crop) to 3:4 using the median border colour, so the whole body stays in frame."""
    rgb = img.convert("RGB")
    arr = np.asarray(rgb)
    border = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
    fill = tuple(int(v) for v in np.median(border, axis=0))
    w, h = rgb.size
    if w * h_ratio > h * w_ratio:
        new_w, new_h = w, int(round(w * h_ratio / w_ratio))
    else:
        new_w, new_h = int(round(h * w_ratio / h_ratio)), h
    canvas = Image.new("RGB", (new_w, new_h), fill)
    canvas.paste(rgb, ((new_w - w) // 2, (new_h - h) // 2))
    return canvas


def garment_image(g: Garment) -> Optional[Image.Image]:
    url = g.original_image_path if g.prefer_original else (g.cutout_image_path or g.original_image_path)
    img = _open_rgba(url) or _open_rgba(g.original_image_path)
    return _on_white(img, 1024) if img is not None else None


def _font(size: int):
    for path in ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def garment_board(images: List[Image.Image]) -> Image.Image:
    """One numbered sheet of all garments, for providers with a small reference-image limit."""
    n = len(images)
    cols = 2 if n <= 4 else 3
    rows = (n + cols - 1) // cols
    cell = 640
    board = Image.new("RGB", (cols * cell, rows * cell), (255, 255, 255))
    draw = ImageDraw.Draw(board)
    font = _font(44)
    for i, img in enumerate(images):
        x0, y0 = (i % cols) * cell, (i // cols) * cell
        im = img.copy()
        im.thumbnail((cell - 80, cell - 90), Image.Resampling.LANCZOS)
        board.paste(im, (x0 + (cell - im.width) // 2, y0 + 70 + (cell - 90 - im.height) // 2))
        draw.ellipse([x0 + 16, y0 + 12, x0 + 76, y0 + 72], fill=(30, 30, 30))
        label = str(i + 1)
        tw = draw.textlength(label, font=font)
        draw.text((x0 + 46 - tw / 2, y0 + 16), label, fill=(255, 255, 255), font=font)
        draw.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], outline=(225, 225, 225), width=2)
    return board


# ---------------------------------------------------------------- prompts

def order_garments(garments: List[Garment]) -> List[Garment]:
    return sorted(garments, key=lambda g: LAYER_ORDER.get(g.category, 9))


def _garment_desc(g: Garment) -> str:
    bits = [CAT_CN.get(g.category, g.category)]
    if g.sub_category:
        bits[0] += f"·{g.sub_category}"
    for v in (g.primary_color, g.material, g.fit_type):
        if v:
            bits.append(v)
    return f"{g.name}（{'，'.join(bits)}）"


def build_tryon_prompt(garments: List[Garment], model_pos: int, garment_pos: List[int], board: bool,
                       fix_notes: Optional[List[str]] = None, debrand: bool = False) -> str:
    cats = {g.category for g in garments}
    if board:
        head = (f"虚拟试穿。第{model_pos}张图是模特；第{garment_pos[0]}张图是单品拼图，"
                f"拼图上的编号对应下面的单品：")
        lines = [f"{i + 1}. {_garment_desc(g)}" for i, g in enumerate(garments)]
    else:
        head = f"虚拟试穿。第{model_pos}张图是模特，其余每张图是一件要穿上的单品："
        lines = [f"第{p}张：{_garment_desc(g)}" for p, g in zip(garment_pos, garments)]

    rules = [
        f"让第{model_pos}张图里的同一个人穿上、且只穿上述全部单品，按「内搭→下装→外套→鞋→包」的层次穿着。",
        "所有参考图中的衣物和配饰都必须直接穿戴在模特身体上；背景必须纯粹干净，严禁在人物周围或空白背景上出现任何悬浮、漂浮、单独摆放或拼贴的衣服、鞋子或包袋。",
        "严格以对应参考图本身呈现的真实颜色、面料质感、图案、版型、长度和细节（领口、纽扣、口袋）为准（文字描述仅作辅助定位），不要凭空改色、不要把浅色/米白色内搭染暗或染成灰色、不要换款。",
        "不要出现任何品牌 logo、商标、标签文字或标志性品牌图案，单品按无品牌的原创款式呈现。",
        "保持人物的脸、发型、肤色、身材比例不变；不要添加清单以外的衣物、配饰或任何文字。",
    ]
    if "outerwear" in cats and cats & {"tops", "one_piece"}:
        rules.append("外套敞开穿在最外层，里面必须清晰穿上清单里的上衣/内搭（若是拉链开衫或卫衣，请拉合或半拉合作为中层穿在模特躯干上），不要替换成其他素色T恤，也不要把任何单品单独留在背景中。")
    if "bottoms" in cats and "tops" in cats:
        rules.append("上衣与下装的衔接按单品版型自然处理（短款露腰线，长款可半塞或自然垂下）。")
    if any(g.category == "accessories" for g in garments):
        rules.append("包或配饰自然地拎在手上、挎在肩上或佩戴在相应位置。")
    rules.append("全身入镜，从头到脚完整可见（包括鞋），正面自然站立，干净的浅灰色摄影棚背景，"
                 "柔和均匀的光线，真实照片质感，竖版 3:4 构图。")
    if debrand:
        rules.append("这是普通的无品牌日常服装：去掉单品上一切可识别的品牌元素（标志、字母、条纹标识、徽章），"
                     "整体是一张原创的日常穿搭照，不模仿任何品牌广告或名人。")
    if fix_notes:
        rules.append("上一次生成有这些问题，这次务必改正：" + "；".join(fix_notes) + "。")
    return head + "\n" + "\n".join(lines) + "\n要求：\n" + "\n".join(f"- {r}" for r in rules)


def _gender_words(profile: UserProfile) -> str:
    from .styling_rules import resolve_profile_gender

    g = resolve_profile_gender(profile)
    if g == "male":
        return "男性"
    if g == "female":
        return "女性"
    style = profile.gender_style or ""
    if "男" in style and "女" not in style:
        return "男性"
    return "女性"


def build_model_prompt(profile: UserProfile) -> str:
    return (
        f"一张真实的时装模特全身照：一位亚洲{_gender_words(profile)}，身高约 {profile.height_cm or 168} 厘米、"
        f"体重约 {profile.weight_kg or 54} 公斤，体型 {profile.body_shape or '匀称'}，肤色 {profile.skin_tone or '自然'}。"
        "穿着贴身的纯白色无袖背心和浅灰色紧身打底裤，赤脚，不戴任何配饰。"
        "正面自然站立，双臂自然下垂并略微离开身体，表情放松，从头顶到脚底完整入镜，人物居中。"
        "纯浅灰色摄影棚背景，柔和均匀的影棚光，真实照片质感，竖版 3:4 构图，不要任何文字或水印。"
    )


# ---------------------------------------------------------------- providers

def _err_text(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except Exception:
        return resp.text[:200]
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or err)[:200]
        if err:
            return str(err)[:200]
        if data.get("message"):
            return f"{data.get('code', '')} {data['message']}".strip()[:200]
    return str(data)[:200]


def _decode_b64(s: str) -> Image.Image:
    if s.startswith("data:"):
        s = s.split(",", 1)[1]
    return Image.open(io.BytesIO(base64.b64decode(s))).convert("RGB")


async def _download(client: httpx.AsyncClient, url: str) -> Image.Image:
    r = await client.get(url)
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("RGB")


def _find_image_ref(obj: Any) -> Optional[Tuple[str, str]]:
    """Find the first generated image in a provider response: ('b64', data) or ('url', url)."""
    if isinstance(obj, dict):
        if isinstance(obj.get("b64_json"), str) and obj["b64_json"]:
            return ("b64", obj["b64_json"])
        if obj.get("type") == "image" and isinstance(obj.get("data"), str) and obj["data"]:
            return ("b64", obj["data"])
        out_img = obj.get("output_image")
        if isinstance(out_img, dict) and isinstance(out_img.get("data"), str):
            return ("b64", out_img["data"])
        for key in ("image", "url"):
            v = obj.get(key)
            if isinstance(v, str) and (v.startswith("http") or v.startswith("data:image")):
                return ("b64", v) if v.startswith("data:") else ("url", v)
        for v in obj.values():
            hit = _find_image_ref(v)
            if hit:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _find_image_ref(v)
            if hit:
                return hit
    return None


async def call_image_model(cfg: TryOnSettings, prompt: str, images: List[str]) -> Image.Image:
    """Send prompt + reference images (data URIs) to the configured provider; return the generated image."""
    provider = cfg.provider or "ark"
    base = (cfg.base_url or _PRESET_BY_ID.get(provider, {}).get("base_url", "")).rstrip("/")
    key = (cfg.api_key or "").strip()
    model = (cfg.model or _PRESET_BY_ID.get(provider, {}).get("model", "")).strip()
    if not key:
        raise TryOnError("还没有填写试穿用的图像模型 API Key。")
    auth = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    if provider == "ark":
        url = f"{base}/images/generations"
        body: Dict[str, Any] = {
            "model": model, "prompt": prompt, "size": ark_size(model),
            "response_format": "b64_json", "watermark": False,
        }
        if _is_seedream_v4(model):
            # group generation switch exists only on Seedream 4.0
            body["sequential_image_generation"] = "disabled"
        if images:
            body["image"] = images if len(images) > 1 else images[0]
        headers = auth
    elif provider == "dashscope":
        url = f"{base}/services/aigc/multimodal-generation/generation"
        content = [{"image": im} for im in images] + [{"text": prompt}]
        body = {
            "model": model,
            "input": {"messages": [{"role": "user", "content": content}]},
            "parameters": {"n": 1, "watermark": False, "prompt_extend": False, "size": f"{OUT_W}*{OUT_H}"},
        }
        headers = auth
    elif provider == "openrouter":
        url = f"{base}/images"
        body = {
            "model": model, "prompt": prompt, "response_format": "b64_json",
            "aspect_ratio": "3:4", "n": 1,
            "input_references": [{"type": "image_url", "image_url": {"url": im}} for im in images],
        }
        headers = auth
    elif provider == "gemini":
        url = f"{base}/interactions"
        inputs: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
        for im in images:
            mime, data = im[5:].split(";base64,", 1)
            inputs.append({"type": "image", "mime_type": mime, "data": data})
        body = {"model": model, "input": inputs,
                "response_format": {"type": "image", "aspect_ratio": "3:4", "image_size": "2K"}}
        headers = {"x-goog-api-key": key, "Api-Revision": "2026-05-20", "Content-Type": "application/json"}
    else:
        raise TryOnError(f"不支持的图像服务：{provider}")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.post(url, json=body, headers=headers)
            if resp.status_code >= 400:
                msg = f"图像模型返回错误（HTTP {resp.status_code}）：{_err_text(resp)}"
                if resp.status_code in (400, 403, 422) and _is_content_filter(_err_text(resp)):
                    raise ContentFilterError(msg)
                raise TryOnError(msg)
            ref = _find_image_ref(resp.json())
            if not ref:
                raise TryOnError(f"图像模型没有返回图片：{_err_text(resp)}")
            kind, val = ref
            return _decode_b64(val) if kind == "b64" else await _download(client, val)
    except TryOnError:
        raise
    except httpx.TimeoutException:
        raise TryOnError("图像模型响应超时，请稍后重试。")
    except httpx.HTTPError as exc:
        raise TryOnError(f"连接图像模型失败：{exc.__class__.__name__}")


# ---------------------------------------------------------------- quality check

# FASHN parser classes
_CLS = {"top": [3], "dress": [4], "skirt": [5], "pants": [6], "bag": [8], "shoes": [15]}
_NEAR = [{"white", "grey", "beige"}, {"grey", "black"}, {"beige", "brown"}, {"brown", "orange"},
         {"red", "pink"}, {"pink", "purple"}, {"yellow", "beige"}, {"blue", "purple"}]


def _families_compatible(a: str, b: str) -> bool:
    if a == b or "other" in (a, b):
        return True
    return any(a in s and b in s for s in _NEAR)


def _expected_regions(garments: List[Garment]) -> List[Tuple[Garment, List[int], bool]]:
    """(garment, parser classes, check colour?) — when a coat is worn, the parser's 'top' is mostly the coat."""
    has_outer = any(g.category == "outerwear" for g in garments)
    out = []
    for g in garments:
        sub = g.sub_category or ""
        if g.category == "outerwear":
            out.append((g, _CLS["top"], True))
        elif g.category == "tops":
            out.append((g, _CLS["top"], not has_outer))
        elif g.category == "one_piece":
            out.append((g, _CLS["dress"] + _CLS["pants"], not has_outer))
        elif g.category == "bottoms":
            out.append((g, _CLS["skirt"] + _CLS["pants"], True))
        elif g.category == "shoes":
            out.append((g, _CLS["shoes"], False))
        elif g.category == "accessories" and "包" in sub + (g.name or ""):
            out.append((g, _CLS["bag"], False))
    return out


def _has_floating_garment(pred: np.ndarray) -> bool:
    """
    Detect disconnected floating garments/accessories pasted onto the empty background
    outside the main person silhouette (downsampled 4x for <30ms BFS).
    """
    h0, w0 = pred.shape
    sw, sh = max(64, w0 // 4), max(64, h0 // 4)
    small_pred = np.asarray(Image.fromarray(pred.astype(np.uint8)).resize((sw, sh), Image.Resampling.NEAREST))
    fg = small_pred > 0
    h, w = fg.shape
    total = h * w
    visited = np.zeros_like(fg, dtype=bool)
    comp_sizes: List[Tuple[int, bool]] = []
    cloth_set = {3, 4, 5, 6, 8, 15}
    for y in range(h):
        for x in range(w):
            if fg[y, x] and not visited[y, x]:
                q = [(y, x)]
                visited[y, x] = True
                head = 0
                has_cloth = False
                while head < len(q):
                    cy, cx = q[head]
                    head += 1
                    if int(small_pred[cy, cx]) in cloth_set:
                        has_cloth = True
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < h and 0 <= nx < w and fg[ny, nx] and not visited[ny, nx]:
                            visited[ny, nx] = True
                            q.append((ny, nx))
                comp_sizes.append((len(q), has_cloth))
    if len(comp_sizes) <= 1:
        return False
    comp_sizes.sort(key=lambda t: -t[0])
    # Any secondary disconnected component containing clothing >= 0.8% of image area is a floating garment leak
    for sz, has_cloth in comp_sizes[1:]:
        if has_cloth and (sz / total) >= 0.008:
            return True
    return False


def check_tryon_result(img: Image.Image, garments: List[Garment]) -> Optional[List[str]]:
    """Return problems found in a generated try-on, or None if the parser isn't available."""
    from .ai_engine import _color_family
    from .image_proc import _run_fashion_parser, extract_garment_colors

    parsed = _run_fashion_parser(img)
    if parsed is None:
        return None
    pred, _, schema = parsed
    if schema.get("top") != 3:  # fallback parser uses different classes; skip the check
        return None
    total = pred.size
    rgb = np.asarray(img.convert("RGB"))
    problems: List[str] = []
    if _has_floating_garment(pred):
        problems.append("画面空白背景上出现了未穿在身上的悬浮衣物，必须将所有单品穿在模特身上并保持背景完全干净")
    for g, classes, check_color in _expected_regions(garments):
        mask = np.isin(pred, classes)
        min_share = 0.0015 if g.category in ("shoes", "accessories") else 0.01
        if mask.sum() / total < min_share:
            problems.append(f"没有看到「{g.name}」")
            continue
        if not check_color:
            continue
        rgba = np.dstack([rgb, (mask * 255).astype(np.uint8)])
        got = extract_garment_colors(Image.fromarray(rgba, "RGBA"))["primary_color"]
        want_f, got_f = _color_family(g.primary_color or ""), _color_family(got)
        if not _families_compatible(want_f, got_f):
            problems.append(f"「{g.name}」应为{g.primary_color}，生成出来像{got}")
    return problems


# ---------------------------------------------------------------- public API

def _save(img: Image.Image, sub: str, name: str) -> str:
    path = IMAGES_DIR / sub / name
    img.convert("RGB").save(path, format="PNG", optimize=True)
    return own_image(f"/images/{sub}/{name}")


def tryon_ready(cfg: Optional[TryOnSettings]) -> bool:
    return bool(cfg and (cfg.api_key or "").strip() and cfg.model_image_path and _disk_path(cfg.model_image_path).exists())


def model_from_photo(photo_url: str) -> str:
    img = _open_rgba(photo_url)
    if img is None:
        raise TryOnError("找不到这张全身照。")
    bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
    bg.alpha_composite(img)
    padded = _pad_to_aspect(bg)
    padded.thumbnail((OUT_W, OUT_H), Image.Resampling.LANCZOS)
    return _save(padded, "photos", f"model_{uuid.uuid4().hex[:10]}.png")


async def generate_virtual_model(cfg: TryOnSettings, profile: UserProfile) -> str:
    prompt = build_model_prompt(profile)
    images: List[str] = []
    if cfg.provider == "dashscope":
        # Image-edit endpoint needs at least one input image: start from a blank studio canvas.
        images = [_data_uri(Image.new("RGB", (768, 1024), (232, 232, 230)))]
        prompt = "在这张空白的浅灰色背景上生成：" + prompt
    img = await call_image_model(cfg, prompt, images)
    return _save(_pad_to_aspect(img), "photos", f"model_{uuid.uuid4().hex[:10]}.png")


def cache_key(cfg: TryOnSettings, garments: List[Garment]) -> str:
    raw = "|".join([PROMPT_VERSION, cfg.provider or "", cfg.model or "", cfg.model_image_path or "",
                    ",".join(str(g.id) for g in order_garments(garments))])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


async def generate_tryon(cfg: TryOnSettings, garments: List[Garment], max_attempts: int = 2,
                         use_cache: bool = True) -> Dict[str, Any]:
    if not tryon_ready(cfg):
        raise TryOnError("请先在「我的档案」里填写图像模型 Key 并设置试穿模特。")
    garments = [g for g in order_garments(garments)]
    pairs = [(g, garment_image(g)) for g in garments]
    pairs = [(g, im) for g, im in pairs if im is not None]
    if not pairs:
        raise TryOnError("这套搭配里的单品都没有可用图片。")
    garments = [g for g, _ in pairs]

    key = cache_key(cfg, garments)
    fname = f"vto_{key}.png"
    if not use_cache:  # "regenerate": new file name so the browser doesn't show the old image
        fname = f"vto_{key}_{uuid.uuid4().hex[:6]}.png"
    elif (IMAGES_DIR / "tryons" / fname).exists():
        return {"tryon_image_path": own_image(f"/images/tryons/{fname}"), "warnings": [], "cached": True, "attempts": 0}

    model_img = _open_rgba(cfg.model_image_path)
    model_rgb = _on_white(model_img, 1536)
    max_refs = _PRESET_BY_ID.get(cfg.provider or "", {}).get("max_refs", 3)
    board = len(pairs) + 1 > max_refs
    if board:
        g_images = [_data_uri(garment_board([im for _, im in pairs]))]
    else:
        g_images = [_data_uri(im) for _, im in pairs]

    # Qwen image edit takes the output aspect ratio from the LAST image, so the model goes last there.
    if cfg.provider == "dashscope":
        images = g_images + [_data_uri(model_rgb)]
        model_pos, garment_pos = len(images), list(range(1, len(g_images) + 1))
    else:
        images = [_data_uri(model_rgb)] + g_images
        model_pos, garment_pos = 1, list(range(2, len(images) + 1))
    if board:
        garment_pos = [garment_pos[0]]

    best: Optional[Tuple[Image.Image, List[str]]] = None
    notes: Optional[List[str]] = None
    attempts = 0
    debrand = filtered = False
    for attempts in range(1, max_attempts + 1):
        prompt = build_tryon_prompt(garments, model_pos, garment_pos, board, notes, debrand=debrand)
        try:
            async with _semaphore():
                img = await call_image_model(cfg, prompt, images)
        except ContentFilterError:
            if filtered or best is not None:
                if best is not None:
                    break  # keep the earlier picture rather than failing
                raise TryOnError(
                    "图像服务的版权/内容审核拦下了这套搭配（这类审核误判很常见）。已经自动换了一种方式重试，仍未通过。"
                    "可以把外观很像知名品牌款的单品（比如德训鞋、标志性包款）换成别的再试，或过一会儿重新生成。")
            # retry once: de-branded prompt, garments merged into one board so the inputs look different
            filtered, debrand = True, True
            if not board:
                board = True
                g_images = [_data_uri(garment_board([im for _, im in pairs]))]
                if cfg.provider == "dashscope":
                    images = g_images + [_data_uri(model_rgb)]
                    model_pos, garment_pos = 2, [1]
                else:
                    images = [_data_uri(model_rgb)] + g_images
                    model_pos, garment_pos = 1, [2]
            continue
        problems = await asyncio.to_thread(check_tryon_result, img, garments)
        if best is None or (problems is not None and len(problems) < len(best[1])):
            best = (img, problems or [])
        if not problems:
            break
        notes = problems

    if best is None:
        raise TryOnError("图像服务的版权/内容审核拦下了这套搭配（这类审核误判很常见），请换掉外观像知名品牌款的单品或稍后重试。")
    img, problems = best
    path = _save(img, "tryons", fname)
    return {"tryon_image_path": path, "warnings": problems, "cached": False, "attempts": attempts}


# ---------------------------------------------------------------- background jobs

JOBS: Dict[str, Dict[str, Any]] = {}
_TASKS: set = set()
_JOB_TTL = 3600


def start_job(kind: str, coro) -> str:
    now = time.time()
    for jid in [j for j, v in JOBS.items() if now - v["created"] > _JOB_TTL]:
        JOBS.pop(jid, None)
    job_id = uuid.uuid4().hex[:12]
    from ..auth import current_user_id  # local import: auth imports models only, but keep services light

    JOBS[job_id] = {"id": job_id, "kind": kind, "status": "running", "created": now, "result": None, "error": "",
                    "owner": current_user_id()}

    async def runner():
        try:
            JOBS[job_id]["result"] = await coro
            JOBS[job_id]["status"] = "done"
        except TryOnError as exc:
            JOBS[job_id].update(status="error", error=str(exc))
        except Exception as exc:  # keep the job pollable even on bugs
            JOBS[job_id].update(status="error", error=f"生成失败：{exc.__class__.__name__}: {exc}"[:300])

    task = asyncio.create_task(runner())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return job_id


def job_status(job_id: str, owner: Optional[int] = None) -> Optional[Dict[str, Any]]:
    job = JOBS.get(job_id)
    if not job or job.get("owner") != owner:  # someone else's job looks like a missing one
        return None
    out = {k: job[k] for k in ("id", "kind", "status", "result", "error")}
    out["elapsed"] = round(time.time() - job["created"], 1)
    return out
