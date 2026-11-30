from __future__ import annotations

import colorsys
import io
import math
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from ..database import BASE_DIR, IMAGES_DIR
from .image_access import own_image

MODELS_DIR = BASE_DIR / "data" / "models"
FASHN_PARSER_PATH = MODELS_DIR / "fashn_human_parser.onnx"
LAMA_INPAINT_PATH = MODELS_DIR / "lama_fp32.onnx"
SEGFORMER_PATH = MODELS_DIR / "segformer_b2_clothes.onnx"
U2NETP_PATH = MODELS_DIR / "u2netp.onnx"

_FASHN_SESSION = None
_LAMA_SESSION = None
_SEGFORMER_SESSION = None
_U2NETP_SESSION = None

FASHION_COLORS = [
    ("曜石黑", (28, 28, 30), "中性"),
    ("深炭灰", (58, 59, 62), "中性"),
    ("高级中灰", (128, 130, 135), "冷调"),
    ("云朵纯白", (245, 246, 248), "中性"),
    ("燕麦米白", (236, 230, 220), "暖调"),
    ("奶油杏色", (232, 218, 198), "暖调"),
    ("经典卡其", (197, 176, 149), "暖调"),
    ("驼色", (178, 142, 104), "暖调"),
    ("焦糖棕", (156, 90, 60), "暖调"),
    ("摩卡深棕", (78, 54, 43), "暖调"),
    ("雾霾浅蓝", (178, 198, 222), "冷调"),
    ("复古丹宁蓝", (82, 106, 142), "冷调"),
    ("藏青深蓝", (36, 48, 78), "冷调"),
    ("鼠尾草绿", (158, 173, 152), "冷调"),
    ("复古橄榄绿", (85, 98, 70), "暖调"),
    ("森林墨绿", (38, 64, 52), "冷调"),
    ("勃艮第酒红", (108, 34, 46), "暖调"),
    ("茱萸粉", (218, 175, 178), "暖调"),
    ("赤陶橘红", (184, 93, 67), "暖调"),
    ("鹅绒暖黄", (238, 214, 148), "暖调"),
    ("薰衣草灰紫", (178, 168, 196), "冷调"),
]


COLOR_FAMILY = {
    "云朵纯白": "white", "燕麦米白": "white",
    "高级中灰": "grey", "深炭灰": "grey", "曜石黑": "black",
    "奶油杏色": "beige", "经典卡其": "beige", "驼色": "brown", "焦糖棕": "brown", "摩卡深棕": "brown",
    "雾霾浅蓝": "blue", "复古丹宁蓝": "blue", "藏青深蓝": "blue",
    "鼠尾草绿": "green", "复古橄榄绿": "green", "森林墨绿": "green",
    "勃艮第酒红": "red", "赤陶橘红": "red", "茱萸粉": "pink",
    "鹅绒暖黄": "yellow", "薰衣草灰紫": "purple",
}


def _get_fashn_session():
    global _FASHN_SESSION
    if _FASHN_SESSION is None and FASHN_PARSER_PATH.exists():
        import onnxruntime as ort

        _FASHN_SESSION = ort.InferenceSession(
            str(FASHN_PARSER_PATH), providers=["CPUExecutionProvider"]
        )
    return _FASHN_SESSION


def _get_lama_session():
    global _LAMA_SESSION
    if _LAMA_SESSION is None and LAMA_INPAINT_PATH.exists():
        import onnxruntime as ort

        _LAMA_SESSION = ort.InferenceSession(
            str(LAMA_INPAINT_PATH), providers=["CPUExecutionProvider"]
        )
    return _LAMA_SESSION


def _get_segformer_session():
    global _SEGFORMER_SESSION
    if _SEGFORMER_SESSION is None and SEGFORMER_PATH.exists():
        import onnxruntime as ort

        _SEGFORMER_SESSION = ort.InferenceSession(
            str(SEGFORMER_PATH), providers=["CPUExecutionProvider"]
        )
    return _SEGFORMER_SESSION


def _get_u2netp_session():
    global _U2NETP_SESSION
    if _U2NETP_SESSION is None and U2NETP_PATH.exists():
        import onnxruntime as ort

        _U2NETP_SESSION = ort.InferenceSession(
            str(U2NETP_PATH), providers=["CPUExecutionProvider"]
        )
    return _U2NETP_SESSION


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def match_fashion_color(rgb: Tuple[int, int, int]) -> Tuple[str, str, str]:
    r, g, b = [max(0, min(255, int(x))) for x in rgb]
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)

    blue_excess = b - max(r, g)
    if blue_excess >= 10 and s >= 0.10:
        if v < 0.30:
            return "藏青深蓝", rgb_to_hex((42, 58, 92)), "冷调"
        elif v < 0.65:
            return "复古丹宁蓝", rgb_to_hex((82, 108, 146)), "冷调"
        else:
            return "雾霾浅蓝", rgb_to_hex((178, 198, 222)), "冷调"

    if s < 0.16 and (v >= 0.78 or (v >= 0.70 and r >= b + 8)):
        if r >= b + 4:
            return "燕麦米白", rgb_to_hex((238, 233, 224)), "暖调"
        return "云朵纯白", rgb_to_hex((242, 244, 248)), "中性"

    # Low-saturation mid/dark tones are greys, not sage/khaki
    if s < 0.12:
        if v < 0.20:
            return "曜石黑", rgb_to_hex((r, g, b)), "中性"
        if v < 0.38:
            return "深炭灰", rgb_to_hex((r, g, b)), "中性"
        return "高级中灰", rgb_to_hex((r, g, b)), "冷调"

    best_name = "自然米灰"
    best_temp = "中性"
    min_dist = float("inf")

    for name, (cr, cg, cb), temp in FASHION_COLORS:
        ch, cs, cv = colorsys.rgb_to_hsv(cr / 255.0, cg / 255.0, cb / 255.0)
        rgb_dist = math.sqrt(2 * (r - cr) ** 2 + 4 * (g - cg) ** 2 + 3 * (b - cb) ** 2)
        sat_penalty = abs(s - cs) * 140.0
        # Prevent warm brown/beige pixels (R > G > B) from matching green palette entries
        hue_penalty = 0.0
        if "绿" in name and r > g + 6:
            hue_penalty = 180.0
        dist = rgb_dist + sat_penalty + hue_penalty
        if dist < min_dist:
            min_dist = dist
            best_name = name
            best_temp = temp

    return best_name, rgb_to_hex((r, g, b)), best_temp


def _dominant_color_clusters(
    pixels: np.ndarray, k: int = 4, iters: int = 12
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Tiny deterministic k-means. Returns (centers, shares) sorted by weighted share, desc.
    Flat studio-white pixels (likely un-cut background) are down-weighted so they only
    win when they truly dominate the garment (e.g. white sneakers).
    """
    px = pixels.astype(np.float32)
    if len(px) > 6000:
        idx = np.linspace(0, len(px) - 1, 6000).astype(int)
        px = px[idx]

    mx = px.max(axis=1)
    mn = px.min(axis=1)
    studio_white = (mn >= 242) & ((mx - mn) <= 6)
    weights = np.where(studio_white, 0.45, 1.0).astype(np.float32)

    k = max(1, min(k, len(px)))
    lum = 0.299 * px[:, 0] + 0.587 * px[:, 1] + 0.114 * px[:, 2]
    order = np.argsort(lum)
    # Init centres at luminance quantiles -> deterministic and spread out
    centers = np.stack(
        [px[order[int((i + 0.5) / k * (len(px) - 1))]] for i in range(k)]
    )
    labels = np.zeros(len(px), dtype=int)
    for _ in range(iters):
        dists = ((px[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        labels = dists.argmin(axis=1)
        for c in range(k):
            m = labels == c
            if m.any():
                centers[c] = np.median(px[m], axis=0)

    shares = np.array([weights[labels == c].sum() for c in range(k)], dtype=np.float32)
    shares = shares / max(float(shares.sum()), 1e-6)

    # Merge near-duplicate clusters so shades of one colour don't split the vote
    keep: List[int] = []
    for c in np.argsort(-shares):
        dup = next(
            (j for j in keep if np.linalg.norm(centers[c] - centers[j]) < 28), None
        )
        if dup is None:
            keep.append(int(c))
        else:
            shares[dup] += shares[c]
            shares[c] = 0
    keep.sort(key=lambda c: -shares[c])
    return centers[keep], shares[keep]


def extract_garment_colors(
    cutout_img: Image.Image, ambient_gain: float = 1.0
) -> Dict[str, str]:
    small = cutout_img.copy()
    small.thumbnail((160, 160))
    arr = np.array(small.convert("RGBA"))
    fg_mask = arr[:, :, 3] > 180
    fg_pixels = arr[fg_mask][:, :3].astype(np.float32)

    if len(fg_pixels) < 20:
        fg_mask = arr[:, :, 3] > 80
        fg_pixels = arr[fg_mask][:, :3].astype(np.float32)
    if len(fg_pixels) < 10:
        fg_pixels = arr[:, :, :3].reshape(-1, 3).astype(np.float32)

    fg_pixels = np.clip(fg_pixels * ambient_gain, 0, 255)

    # Area-dominant colour via k-means. The old approach took the median of the
    # *brighter half* of pixels, so highlights / leaked studio-white background
    # (e.g. the hole inside a bag strap) won over the real body colour.
    centers, shares = _dominant_color_clusters(fg_pixels, k=4)

    # Shading splits one fabric into several clusters (light blue / mid blue /
    # shadow blue). Vote per colour *family* so those shares add up.
    family_share: Dict[str, float] = {}
    fam_lum_max: Dict[str, float] = {}
    named = []
    for center, share in zip(centers, shares):
        name, hex_val, temp = match_fashion_color(tuple(int(x) for x in center))
        fam = COLOR_FAMILY.get(name, name)
        family_share[fam] = family_share.get(fam, 0.0) + float(share)
        named.append((name, hex_val, temp, fam, float(share)))
        family_lum = 0.299 * center[0] + 0.587 * center[1] + 0.114 * center[2]
        fam_lum_max[fam] = max(fam_lum_max.get(fam, 0.0), float(family_lum))

    ranked = sorted(family_share.items(), key=lambda kv: -kv[1])
    win_fam = ranked[0][0]
    # Pale coloured garments read as "white" under studio light; a real white
    # garment rarely has 40%+ of *light* chromatic pixels. Dark accents (a gum
    # sole, a leather trim) don't count — they're details, not the base colour.
    if win_fam == "white":
        chroma = [(f, v) for f, v in ranked if f not in ("white", "grey", "black") and fam_lum_max.get(f, 0) >= 140]
        if chroma and chroma[0][1] >= 0.40:
            win_fam = chroma[0][0]

    primary_name, primary_hex, color_temp, _, _ = max(
        (n for n in named if n[3] == win_fam), key=lambda n: n[4]
    )

    sec_name, sec_hex = "", ""
    for fam, share in ranked:
        if fam == win_fam or share < 0.15:
            continue
        cand = max((n for n in named if n[3] == fam), key=lambda n: n[4])
        sec_name, sec_hex = cand[0], cand[1]
        break

    return {
        "primary_color": primary_name,
        "primary_color_hex": primary_hex,
        "secondary_color": sec_name,
        "secondary_color_hex": sec_hex,
        "color_temp": color_temp,
    }


def _clean_and_fill_garment_mask(
    raw_mask: np.ndarray, fill_holes: bool = True
) -> np.ndarray:
    h, w = raw_mask.shape
    if raw_mask.sum() < 50:
        return raw_mask

    pil_m = Image.fromarray((raw_mask.astype(np.uint8)) * 255)
    pil_m = pil_m.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7))
    mask = np.array(pil_m) > 127

    sh, sw = max(32, h // 2), max(32, w // 2)
    small = (
        np.array(
            Image.fromarray(mask.astype(np.uint8) * 255).resize(
                (sw, sh), Image.Resampling.NEAREST
            )
        )
        > 127
    )

    visited = np.zeros_like(small, dtype=bool)
    comps: List[List[Tuple[int, int]]] = []
    for y in range(sh):
        for x in range(sw):
            if small[y, x] and not visited[y, x]:
                comp = []
                q = [(y, x)]
                visited[y, x] = True
                head = 0
                while head < len(q):
                    cy, cx = q[head]
                    head += 1
                    comp.append((cy, cx))
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if (
                            0 <= ny < sh
                            and 0 <= nx < sw
                            and small[ny, nx]
                            and not visited[ny, nx]
                        ):
                            visited[ny, nx] = True
                            q.append((ny, nx))
                comps.append(comp)

    if comps:
        max_len = max(len(c) for c in comps)
        clean_small = np.zeros_like(small, dtype=bool)
        for c in comps:
            if len(c) >= max(12, int(max_len * 0.06)):
                for cy, cx in c:
                    clean_small[cy, cx] = True
        small = clean_small

    if fill_holes:
        padded = np.pad(small, 1, mode="constant", constant_values=False)
        inv = ~padded
        bg_vis = np.zeros_like(inv, dtype=bool)
        bg_vis[0, 0] = True
        q = [(0, 0)]
        head = 0
        while head < len(q):
            cy, cx = q[head]
            head += 1
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if (
                    0 <= ny < sh + 2
                    and 0 <= nx < sw + 2
                    and inv[ny, nx]
                    and not bg_vis[ny, nx]
                ):
                    bg_vis[ny, nx] = True
                    q.append((ny, nx))
        small = ~bg_vis[1:-1, 1:-1]

    clean_full = (
        np.array(
            Image.fromarray(small.astype(np.uint8) * 255).resize(
                (w, h), Image.Resampling.BILINEAR
            )
        )
        > 127
    )
    return clean_full


def _inpaint_hood_and_collar_with_lama(
    rgba_full: np.ndarray,
    upper_mask: np.ndarray,
    pred_map: np.ndarray,
    upsampled_probs: np.ndarray,
    face_cls: int,
    neck_cls: Optional[int],
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Use LaMa-ONNX deep neural inpainting to naturally reconstruct the inner back hood / back collar lining
    inside the U-shaped neck cavity left when the model's head/neck is removed.
    """
    lama_sess = _get_lama_session()
    if lama_sess is None:
        return rgba_full, upper_mask

    h, w, _ = rgba_full.shape
    rgb = rgba_full[:, :, :3]
    ys, xs = np.where(upper_mask)
    if len(ys) < 250:
        return rgba_full, upper_mask

    y_min, y_max = int(ys.min()), int(ys.max())
    uh = max(1, y_max - y_min)
    hood_y1 = y_min + int(uh * 0.26)

    neck_classes = [face_cls] + ([neck_cls] if neck_cls is not None else [])
    neck_ys, neck_xs = np.where(
        np.isin(pred_map, neck_classes) & (np.arange(h)[:, None] < hood_y1)
    )
    # Only run hood/collar neck-cavity reconstruction when a human face/neck was actually present in the collar
    if len(neck_xs) < 15:
        return rgba_full, upper_mask

    neck_cx = int(np.median(neck_xs))

    left_wall_rows, right_wall_rows = [], []
    for y in range(y_min, hood_y1):
        r_xs = np.where(upper_mask[y])[0]
        lw = r_xs[r_xs < neck_cx]
        rw = r_xs[r_xs >= neck_cx]
        if len(lw) >= 6:
            left_wall_rows.append((y, int(lw.max())))
        if len(rw) >= 6:
            right_wall_rows.append((y, int(rw.min())))

    if not left_wall_rows or not right_wall_rows:
        return rgba_full, upper_mask

    hood_cavity_mask = np.zeros((h, w), dtype=bool)
    y_top_L, x_top_L = left_wall_rows[0]
    y_top_R, x_top_R = right_wall_rows[0]

    for y in range(y_min, hood_y1):
        r_xs = np.where(upper_mask[y])[0]
        lw = r_xs[r_xs < neck_cx]
        rw = r_xs[r_xs >= neck_cx]
        inner_L = int(lw.max()) if len(lw) > 0 else x_top_L
        inner_R = int(rw.min()) if len(rw) > 0 else x_top_R
        if 4 < (inner_R - inner_L) < int((xs.max() - xs.min()) * 0.48):
            for x in range(inner_L, inner_R + 1):
                tx = np.clip(
                    (x - x_top_L) / max(1.0, float(x_top_R - x_top_L)), 0.0, 1.0
                )
                smooth_t = tx * tx * (3.0 - 2.0 * tx)
                curve_y = (
                    (1.0 - smooth_t) * (y_top_L + 4)
                    + smooth_t * (y_top_R + 4)
                    + 8.0 * (4.0 * tx * (1.0 - tx))
                )
                if y >= int(curve_y) and not upper_mask[y, x]:
                    hood_cavity_mask[y, x] = True

    if hood_cavity_mask.sum() < 40:
        return rgba_full, upper_mask

    # Build 2D mirror-tiled pure fabric context from the clean center chest of the garment
    chest_y0 = min(h - 10, y_min + int(uh * 0.30))
    chest_y1 = min(h, y_min + int(uh * 0.50))
    chest_x0 = max(0, neck_cx - 32)
    chest_x1 = min(w, neck_cx + 32)
    p = rgb[chest_y0:chest_y1, chest_x0:chest_x1]
    if p.size < 30:
        return rgba_full, upper_mask

    p2 = np.concatenate([p, p[:, ::-1, :]], axis=1)
    p4 = np.concatenate([p2, p2[::-1, :, :]], axis=0)
    ph, pw, _ = p4.shape
    tiled_fleece = np.tile(p4, (h // ph + 1, w // pw + 1, 1))[:h, :w]
    dark_fleece = (tiled_fleece.astype(np.float32) * 0.78).astype(np.uint8)

    # Strictly restrict LaMa mask to hood_cavity_mask dilated by 6px (covers any residual skin rim without touching shoulders)
    inpaint_dilated = (
        np.array(
            Image.fromarray(hood_cavity_mask.astype(np.uint8) * 255).filter(
                ImageFilter.MaxFilter(13)
            )
        )
        > 127
    )

    context_rgb = rgb.copy()
    context_rgb[~upper_mask] = dark_fleece[~upper_mask]
    context_rgb[inpaint_dilated] = dark_fleece[inpaint_dilated]

    roi_x0 = max(0, neck_cx - 256)
    roi_x1 = min(w, roi_x0 + 512)
    if roi_x1 - roi_x0 < 512:
        roi_x0 = max(0, roi_x1 - 512)
    roi_y0 = max(0, y_min - 30)
    roi_y1 = min(h, roi_y0 + 512)

    roi_img = Image.fromarray(context_rgb[roi_y0:roi_y1, roi_x0:roi_x1]).resize(
        (512, 512), Image.Resampling.BILINEAR
    )
    roi_msk = Image.fromarray(
        inpaint_dilated[roi_y0:roi_y1, roi_x0:roi_x1].astype(np.uint8) * 255
    ).resize((512, 512), Image.Resampling.NEAREST)

    lama_in_img = np.transpose(np.array(roi_img, dtype=np.float32) / 255.0, (2, 0, 1))[
        None, ...
    ]
    lama_in_msk = (np.array(roi_msk, dtype=np.float32) > 127).astype(np.float32)[
        None, None, ...
    ]

    lama_out = lama_sess.run(None, {"image": lama_in_img, "mask": lama_in_msk})[0][0]
    lama_out_rgb = np.clip(np.transpose(lama_out, (1, 2, 0)), 0, 255).astype(np.uint8)
    lama_out_resized = np.array(
        Image.fromarray(lama_out_rgb).resize(
            (roi_x1 - roi_x0, roi_y1 - roi_y0), Image.Resampling.BILINEAR
        )
    )

    final_rgba = rgba_full.copy()
    roi_patch = final_rgba[roi_y0:roi_y1, roi_x0:roi_x1, :3].copy()
    roi_fleece = dark_fleece[roi_y0:roi_y1, roi_x0:roi_x1].astype(np.float32)
    grain_delta = roi_fleece - roi_fleece.mean()

    synthesized = np.clip(
        lama_out_resized.astype(np.float32) * 0.88 + grain_delta * 0.45, 0, 255
    ).astype(np.uint8)
    roi_rep = inpaint_dilated[roi_y0:roi_y1, roi_x0:roi_x1] & (
        upper_mask[roi_y0:roi_y1, roi_x0:roi_x1]
        | hood_cavity_mask[roi_y0:roi_y1, roi_x0:roi_x1]
    )
    roi_patch[roi_rep] = synthesized[roi_rep]
    final_rgba[roi_y0:roi_y1, roi_x0:roi_x1, :3] = roi_patch

    final_mask = upper_mask | hood_cavity_mask
    return final_rgba, final_mask


def _crop_and_center_on_studio_canvas(
    rgba_full: np.ndarray,
    binary_mask: np.ndarray,
    canvas_w: int = 600,
    canvas_h: int = 720,
) -> Image.Image:
    h, w = binary_mask.shape
    ys, xs = np.where(binary_mask)
    if len(ys) == 0:
        return Image.fromarray(rgba_full)

    mask_u8 = (binary_mask.astype(np.uint8)) * 255
    mask_pil = Image.fromarray(mask_u8)
    mask_pil = mask_pil.filter(ImageFilter.MedianFilter(size=5))
    mask_pil = mask_pil.filter(ImageFilter.GaussianBlur(radius=1.4))

    isolated = rgba_full.copy()
    isolated[:, :, 3] = np.array(mask_pil)

    y0, y1 = max(0, int(ys.min()) - 8), min(h, int(ys.max()) + 9)
    x0, x1 = max(0, int(xs.min()) - 8), min(w, int(xs.max()) + 9)
    cropped = Image.fromarray(isolated[y0:y1, x0:x1])

    target_w = int(canvas_w * 0.82)
    target_h = int(canvas_h * 0.82)
    cropped.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    ox = (canvas_w - cropped.width) // 2
    oy = (canvas_h - cropped.height) // 2
    canvas.alpha_composite(cropped, (ox, oy))
    return canvas


def _run_fashion_parser(
    img: Image.Image,
) -> Optional[Tuple[np.ndarray, np.ndarray, Dict[str, Any]]]:
    """
    Prefer FASHN SegFormer-B4 (`fashn_human_parser.onnx`) for higher precision fashion parsing,
    falling back to `segformer_b2_clothes.onnx` if unavailable.
    Returns (pred_map, upsampled_probs, schema_map).
    """
    sess = _get_fashn_session()
    if sess is not None:
        schema = {
            "engine_name": "FASHN SegFormer-B4 + LaMa-ONNX",
            "bg": 0,
            "face": 1,
            "hair": 2,
            "top": 3,
            "dress": 4,
            "skirt": 5,
            "pants": 6,
            "bag": 8,
            "hat": 9,
            "scarf": 10,
            "arms": [12, 13],
            "shoes": [15],
            "neck": 16,
            "all_clothes": [3, 4, 5, 6, 7, 8, 9, 10, 15],
        }
    else:
        sess = _get_segformer_session()
        if sess is None:
            return None
        schema = {
            "engine_name": "SegFormer-B2 + LaMa-ONNX",
            "bg": 0,
            "face": 11,
            "hair": 2,
            "top": 4,
            "dress": 7,
            "skirt": 5,
            "pants": 6,
            "bag": 16,
            "hat": 1,
            "scarf": 17,
            "arms": [14, 15],
            "shoes": [9, 10],
            "neck": None,
            "all_clothes": [1, 4, 5, 6, 7, 8, 9, 10, 16, 17],
        }

    w, h = img.size
    rgb_512 = img.convert("RGB").resize((512, 512), Image.Resampling.BILINEAR)
    arr = np.array(rgb_512, dtype=np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    norm = (arr - mean) / std
    chw = np.transpose(norm, (2, 0, 1))[None, ...]

    logits = sess.run(None, {"pixel_values": chw})[0][0]
    exp_l = np.exp(logits - np.max(logits, axis=0, keepdims=True))
    probs = exp_l / np.sum(exp_l, axis=0, keepdims=True)

    num_classes = logits.shape[0]
    upsampled = np.empty((num_classes, h, w), dtype=np.float32)
    for c in range(num_classes):
        ch_img = Image.fromarray(probs[c]).resize((w, h), Image.Resampling.BILINEAR)
        upsampled[c] = np.array(ch_img, dtype=np.float32)

    pred_map = np.argmax(upsampled, axis=0).astype(np.uint8)
    return pred_map, upsampled, schema


def _run_u2netp_salient_matting(img: Image.Image) -> Optional[Image.Image]:
    sess = _get_u2netp_session()
    if sess is None:
        return None

    w, h = img.size
    rgb_320 = img.convert("RGB").resize((320, 320), Image.Resampling.BILINEAR)
    arr = np.array(rgb_320, dtype=np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    norm = (arr - mean) / std
    chw = np.transpose(norm, (2, 0, 1))[None, ...]

    in_name = sess.get_inputs()[0].name
    pred = sess.run(None, {in_name: chw})[0][0, 0]
    p_min, p_max = float(pred.min()), float(pred.max())
    if p_max > p_min:
        pred = (pred - p_min) / (p_max - p_min)

    mask_u8 = (np.clip(pred, 0.0, 1.0) * 255.0).astype(np.uint8)
    mask_pil = Image.fromarray(mask_u8).resize((w, h), Image.Resampling.BILINEAR)

    rgba = np.array(img.convert("RGBA"))
    clean_m = _clean_and_fill_garment_mask(np.array(mask_pil) > 110, fill_holes=True)
    cut = _crop_and_center_on_studio_canvas(rgba, clean_m)
    return cut


# ---------------------------------------------------------------------------
# Generic mask / inpainting helpers (numpy + PIL only)
# ---------------------------------------------------------------------------

def _odd(n: float) -> int:
    n = max(3, int(n))
    return n if n % 2 else n + 1


def _resize_mask(mask: np.ndarray, size: Tuple[int, int], resample=Image.Resampling.NEAREST) -> np.ndarray:
    """size = (w, h)"""
    return np.array(Image.fromarray(mask.astype(np.uint8) * 255).resize(size, resample)) > 127


def _dilate(mask: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return mask
    return np.array(Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(_odd(k)))) > 127


def _erode(mask: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return mask
    return np.array(Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(_odd(k)))) > 127


def _close_mask_lowres(mask: np.ndarray, k_full: int, scale: int = 4) -> np.ndarray:
    """Morphological closing with a large kernel, computed at 1/scale resolution."""
    h, w = mask.shape
    sw, sh = max(8, w // scale), max(8, h // scale)
    small = _resize_mask(mask, (sw, sh), Image.Resampling.BILINEAR)
    k = _odd(k_full / scale)
    closed = _erode(_dilate(small, k), k)
    return _resize_mask(closed, (w, h), Image.Resampling.BILINEAR)


def _components_lowres(mask: np.ndarray, scale: int = 3) -> Tuple[np.ndarray, int]:
    """4-connected labelling on a downscaled grid. Returns (label map at full res, count)."""
    h, w = mask.shape
    sw, sh = max(8, w // scale), max(8, h // scale)
    small = _resize_mask(mask, (sw, sh), Image.Resampling.BILINEAR)
    labels = np.zeros((sh, sw), dtype=np.int32)
    n = 0
    for y in range(sh):
        row = small[y]
        if not row.any():
            continue
        for x in np.where(row & (labels[y] == 0))[0]:
            if labels[y, x]:
                continue
            n += 1
            labels[y, x] = n
            q = [(y, x)]
            head = 0
            while head < len(q):
                cy, cx = q[head]
                head += 1
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < sh and 0 <= nx < sw and small[ny, nx] and not labels[ny, nx]:
                        labels[ny, nx] = n
                        q.append((ny, nx))
    full = np.array(Image.fromarray(labels.astype(np.int32)).resize((w, h), Image.Resampling.NEAREST))
    return full, n


def _fill_holes_lowres(mask: np.ndarray, scale: int = 3) -> np.ndarray:
    """Return the hole region (enclosed background) of a mask."""
    h, w = mask.shape
    sw, sh = max(8, w // scale), max(8, h // scale)
    small = _resize_mask(mask, (sw, sh), Image.Resampling.BILINEAR)
    padded = np.pad(~small, 1, constant_values=True)
    seen = np.zeros_like(padded)
    seen[0, 0] = True
    q = [(0, 0)]
    head = 0
    ph, pw = padded.shape
    while head < len(q):
        cy, cx = q[head]
        head += 1
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < ph and 0 <= nx < pw and padded[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True
                q.append((ny, nx))
    holes_small = padded & ~seen
    holes_small = holes_small[1:-1, 1:-1]
    return _resize_mask(holes_small, (w, h), Image.Resampling.NEAREST) & ~mask


def _refine_mask_fullres(raw: np.ndarray, clean_lowres_up: np.ndarray) -> np.ndarray:
    """Keep full-resolution boundary detail of `raw` while using the cleaned low-res mask for topology."""
    return (raw & _dilate(clean_lowres_up, 7)) | _erode(clean_lowres_up, 7)


def _push_pull_fill(rgb: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Fill invalid pixels with smoothly extended colours from valid pixels (pyramid push-pull)."""
    img = rgb.astype(np.float32)
    w8 = valid.astype(np.float32)
    levels = []
    cur_c, cur_w = img * w8[..., None], w8
    while True:
        levels.append((cur_c, cur_w))
        h, w = cur_w.shape
        if h <= 2 or w <= 2 or cur_w.min() > 0:
            break
        ph, pw = h + (h % 2), w + (w % 2)
        c = np.pad(cur_c, ((0, ph - h), (0, pw - w), (0, 0)))
        ww = np.pad(cur_w, ((0, ph - h), (0, pw - w)))
        cur_c = c.reshape(ph // 2, 2, pw // 2, 2, 3).sum(axis=(1, 3))
        cur_w = ww.reshape(ph // 2, 2, pw // 2, 2).sum(axis=(1, 3))
    # pull: coarse -> fine
    c, ww = levels[-1]
    filled = c / np.maximum(ww, 1e-6)[..., None]
    for c, ww in reversed(levels[:-1]):
        h, w = ww.shape
        up = np.repeat(np.repeat(filled, 2, axis=0), 2, axis=1)[:h, :w]
        own = c / np.maximum(ww, 1e-6)[..., None]
        alpha = np.clip(ww, 0, 1)[..., None]
        filled = own * alpha + up * (1 - alpha)
    return np.clip(filled, 0, 255)


def _lama_fill(rgb: np.ndarray, hole: np.ndarray, keep: np.ndarray) -> np.ndarray:
    """
    Inpaint `hole` with LaMa. Context outside `keep | hole` is replaced by colours extended
    from the garment itself, so background / skin never bleeds into the reconstruction.
    """
    sess = _get_lama_session()
    if sess is None or hole.sum() < 20:
        return rgb
    h, w, _ = rgb.shape
    ys, xs = np.where(hole | keep)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    side = int(max(y1 - y0, x1 - x0) * 1.08) + 16
    cy, cx = (y0 + y1) // 2, (x0 + x1) // 2
    ry0, rx0 = max(0, cy - side // 2), max(0, cx - side // 2)
    ry1, rx1 = min(h, ry0 + side), min(w, rx0 + side)
    crop = rgb[ry0:ry1, rx0:rx1]
    c_keep = keep[ry0:ry1, rx0:rx1] & ~hole[ry0:ry1, rx0:rx1]
    c_hole = _dilate(hole[ry0:ry1, rx0:rx1], 5)
    ctx = _push_pull_fill(crop, c_keep)
    ctx[c_keep] = crop[c_keep]
    ch, cw = c_keep.shape

    in_img = Image.fromarray(ctx.astype(np.uint8)).resize((512, 512), Image.Resampling.BICUBIC)
    in_msk = _resize_mask(c_hole, (512, 512), Image.Resampling.BILINEAR)
    out = sess.run(
        None,
        {
            "image": np.transpose(np.array(in_img, dtype=np.float32) / 255.0, (2, 0, 1))[None],
            "mask": in_msk.astype(np.float32)[None, None],
        },
    )[0][0]
    out = np.clip(np.transpose(out, (1, 2, 0)), 0, 255).astype(np.uint8)
    out = np.array(Image.fromarray(out).resize((cw, ch), Image.Resampling.BICUBIC)).astype(np.float32)

    # Feathered composite: full replacement inside hole, soft blend in a thin rim
    soft = np.array(
        Image.fromarray(c_hole.astype(np.uint8) * 255).filter(ImageFilter.GaussianBlur(2.0)),
        dtype=np.float32,
    )[..., None] / 255.0
    soft = np.where(hole[ry0:ry1, rx0:rx1][..., None], 1.0, soft)
    blended = crop.astype(np.float32) * (1 - soft) + out * soft
    result = rgb.copy()
    result[ry0:ry1, rx0:rx1] = np.clip(blended, 0, 255).astype(np.uint8)
    return result


def _amodal_extend_vertical_edges(
    mask: np.ndarray, occ: np.ndarray, min_occ_frac: float = 0.55
) -> np.ndarray:
    """
    Row-wise silhouette completion for vertical garments (trousers, skirts, dresses):
    where the left/right edge is hidden by an occluder, interpolate the edge from
    un-occluded rows above/below and add the span if it is mostly occluder pixels.
    """
    h, w = mask.shape
    rows = np.where(mask.any(axis=1))[0]
    if len(rows) < 20:
        return mask
    xl = np.full(h, -1, dtype=np.float32)
    xr = np.full(h, -1, dtype=np.float32)
    unc_l = np.zeros(h, dtype=bool)
    unc_r = np.zeros(h, dtype=bool)
    occ_d = _dilate(occ, 5)
    for y in rows:
        xs = np.where(mask[y])[0]
        xl[y], xr[y] = xs.min(), xs.max()
        unc_l[y] = occ_d[y, max(0, int(xl[y]) - 6) : int(xl[y]) + 1].any()
        unc_r[y] = occ_d[y, int(xr[y]) : min(w, int(xr[y]) + 7)].any()
    out = mask.copy()
    for xs_arr, unc, side in ((xl, unc_l, "L"), (xr, unc_r, "R")):
        good = rows[~unc[rows]]
        bad = rows[unc[rows]]
        if len(good) < 8 or len(bad) == 0:
            continue
        est = np.interp(bad, good, xs_arr[good])
        for y, e in zip(bad, est):
            e = int(round(e))
            if side == "L" and e < xs_arr[y]:
                a, b = e, int(xs_arr[y])
            elif side == "R" and e > xs_arr[y]:
                a, b = int(xs_arr[y]) + 1, e + 1
            else:
                continue
            a, b = max(0, a), min(w, b)
            if b - a <= 0:
                continue
            if occ_d[y, a:b].mean() >= min_occ_frac:
                out[y, a:b] = True
    # smooth the new contour a little
    return _erode(_dilate(out, 5), 5) | mask


def _trim_background_fringe(rgb: np.ndarray, mask: np.ndarray, background: np.ndarray) -> np.ndarray:
    """
    The parser runs at 512px, so its masks overshoot by a few pixels. Where the
    surrounding background is uniform (studio / wall), drop edge pixels that
    match the background colour.
    """
    ring = _dilate(mask, 21) & ~_dilate(mask, 5) & background
    if ring.sum() < 200:
        return mask
    bg_px = rgb[ring].astype(np.float32)
    bg_med = np.median(bg_px, axis=0)
    if float(np.median(np.linalg.norm(bg_px - bg_med, axis=1))) > 14:
        return mask  # busy background, colour test unreliable
    g_med = np.median(rgb[_erode(mask, 9)].astype(np.float32), axis=0) if _erode(mask, 9).any() else None
    band = mask & ~_erode(mask, 13)
    d_bg = np.linalg.norm(rgb.astype(np.float32) - bg_med, axis=2)
    drop = band & (d_bg < 18)
    if g_med is not None:
        d_g = np.linalg.norm(rgb.astype(np.float32) - g_med, axis=2)
        drop &= d_bg < d_g  # only if it looks more like background than garment
    return mask & ~drop


def _smooth_top_contour(mask: np.ndarray, frac: float = 0.22) -> np.ndarray:
    """Waistbands hidden under a top come out ragged; smooth the top contour column-wise."""
    cols = np.where(mask.any(axis=0))[0]
    if len(cols) < 20:
        return mask
    top = np.array([np.argmax(mask[:, x]) for x in cols], dtype=np.float32)
    win = max(5, int(len(cols) * frac)) | 1
    pad = np.pad(top, win // 2, mode="edge")
    smooth = np.array([np.median(pad[i : i + win]) for i in range(len(cols))])
    out = mask.copy()
    for x, t, s_ in zip(cols, top, smooth):
        if t < s_:  # spike sticking up above the smoothed waistline
            out[int(t) : int(s_), x] = False
    return out


def _complete_occluded_garment(
    rgba: np.ndarray,
    garment: np.ndarray,
    occluder: np.ndarray,
    background: np.ndarray,
    vertical: bool,
) -> Tuple[np.ndarray, np.ndarray, int]:
    """
    Amodal completion: estimate where the garment continues behind occluders
    (hands, arms, hair, bags), then let LaMa repaint only those pixels.
    Returns (rgba, completed_mask, n_pixels_inpainted).
    """
    ys, xs = np.where(garment)
    if len(ys) < 300:
        return rgba, garment, 0
    gh = ys.max() - ys.min() + 1
    rgb = rgba[:, :, :3].astype(np.float32)

    # The parser often labels the edge of a hand / bag strap as garment. Near
    # occluders, pixels whose colour is far from the garment's own colours are
    # re-assigned to the occluder so they get repainted.
    near = garment & _dilate(occluder, 15)
    core = garment & ~near
    if core.sum() > 500 and near.any():
        g_med = np.median(rgb[core], axis=0)
        core_d = np.linalg.norm(rgb[core] - g_med, axis=1)
        lim = max(45.0, float(np.percentile(core_d, 97)) * 1.3)
        bleed = near & (np.linalg.norm(rgb - g_med, axis=2) > lim)
        garment = garment & ~bleed
        occluder = occluder | bleed

    occ = occluder & ~garment
    # 1) concavities / holes filled by occluders
    closed = _close_mask_lowres(garment, max(15, gh * 0.08))
    holes = _fill_holes_lowres(garment)
    # Closing may only fill gaps the garment encloses; it must not grow the
    # silhouette outward (e.g. into a hand gripping a bag next to the leg).
    left = np.maximum.accumulate(garment, axis=1)
    right = np.maximum.accumulate(garment[:, ::-1], axis=1)[:, ::-1]
    enclosed = left & right
    if not vertical:
        up = np.maximum.accumulate(garment, axis=0)
        down = np.maximum.accumulate(garment[::-1], axis=0)[::-1]
        enclosed |= up & down
    amodal = garment | (((closed & enclosed) | holes) & _dilate(occ, 5))
    # 2) side edges hidden by occluders (trousers next to a bag / hand)
    if vertical:
        amodal = _amodal_extend_vertical_edges(amodal, occ)
    # never add confident background
    amodal &= ~(background & ~holes)
    hole = amodal & ~garment
    n = int(hole.sum())
    if n < 40:
        return rgba, garment, 0
    out = rgba.copy()
    out[:, :, :3] = _lama_fill(rgba[:, :, :3], hole, garment)
    return out, amodal, n


_CATEGORY_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "tops": dict(sub_category="质感上衣", fit_type="合身", material="精选棉质混纺", seasons=["春", "秋"], temp_min=12, temp_max=24),
    "outerwear": dict(sub_category="外套", fit_type="宽松", material="挺括面料", seasons=["秋", "冬"], temp_min=0, temp_max=18),
    "bottoms": dict(sub_category="下装", fit_type="合身", material="精选面料", seasons=["春", "秋", "冬"], temp_min=5, temp_max=26),
    "one_piece": dict(sub_category="连衣裙", fit_type="合身", material="垂感面料", seasons=["春", "夏", "秋"], temp_min=16, temp_max=30),
    "shoes": dict(sub_category="鞋履", fit_type="合身", material="皮革/织物", seasons=["春", "夏", "秋", "冬"], temp_min=0, temp_max=30),
    "accessories": dict(sub_category="包袋配饰", fit_type="合身", material="精选材质", seasons=["春", "夏", "秋", "冬"], temp_min=-10, temp_max=35),
}


def _make_segment_item(
    part_key: str,
    part_label: str,
    category: str,
    sub_category: str,
    rgba: np.ndarray,
    mask: np.ndarray,
    uid: str,
    orig_rel_url: str,
    total_pixels: int,
    ambient_gain: float,
    source: str,
    note: str = "",
) -> Dict[str, Any]:
    cut = _crop_and_center_on_studio_canvas(rgba, mask)
    fname = f"cut_{uid}_{part_key}.png"
    cut.save(IMAGES_DIR / "cutouts" / fname, format="PNG", optimize=True)
    colors = extract_garment_colors(cut, ambient_gain=ambient_gain)
    d = dict(_CATEGORY_DEFAULTS.get(category, _CATEGORY_DEFAULTS["tops"]))
    d["sub_category"] = sub_category or d["sub_category"]
    return {
        "part_key": part_key,
        "part_label": part_label,
        "name": f"{colors['primary_color']}{d['sub_category']}",
        "category": category,
        "original_image_path": orig_rel_url,
        "cutout_image_path": own_image(f"/images/cutouts/{fname}"),
        "area_ratio": round(float(mask.sum()) / total_pixels * 100, 1),
        **d,
        "style_tags": ["极简智性 (Clean Fit)"],
        "occasions": ["日常通勤", "周末休闲"],
        "ai_description": f"由 {source} 提取的{colors['primary_color']}{d['sub_category']}。{note}".strip(),
        "ai_source": source,
        **colors,
    }


_FLATLAY_CLASS_TO_CAT = {
    # FASHN label -> (category, sub_category, part label)
    3: ("tops", "上衣", "上装"),
    4: ("one_piece", "连衣裙", "连身裙装"),
    5: ("bottoms", "半身裙", "半身裙"),
    6: ("bottoms", "裤装", "下装裤子"),
    7: ("accessories", "腰带", "腰带"),
    8: ("accessories", "包袋", "包袋配饰"),
    9: ("accessories", "帽子", "帽子"),
    10: ("accessories", "围巾", "围巾"),
    11: ("accessories", "眼镜", "眼镜"),
    15: ("shoes", "鞋履", "鞋履"),
    17: ("accessories", "饰品", "饰品"),
}


def _segment_flat_lay(
    img: Image.Image,
    rgba_full: np.ndarray,
    pred_map: Optional[np.ndarray],
    uid: str,
    orig_rel_url: str,
) -> List[Dict[str, Any]]:
    """
    Flat-lay / product photos (no person): separate each object from the backdrop
    and from each other, instead of assuming garments are worn on a body.
    """
    rgb = rgba_full[:, :, :3].astype(np.float32)
    h, w = rgb.shape[:2]
    total = h * w
    b = max(4, int(min(h, w) * 0.03))
    border = np.concatenate(
        [rgb[:b].reshape(-1, 3), rgb[-b:].reshape(-1, 3), rgb[:, :b].reshape(-1, 3), rgb[:, -b:].reshape(-1, 3)]
    )
    bg_col = np.median(border, axis=0)
    border_dist = np.linalg.norm(border - bg_col, axis=1)
    if np.percentile(border_dist, 90) > 45:
        return []  # busy background: not a flat lay, let the caller fall back

    dist = np.linalg.norm(rgb - bg_col, axis=2)
    thr = max(20.0, float(np.percentile(border_dist, 97)) * 1.6)
    lum = rgb.mean(axis=2)
    chroma = rgb - lum[..., None]
    bg_chroma = bg_col - bg_col.mean()
    # soft drop shadows: darker than backdrop but same hue
    shadow = (lum < bg_col.mean() - 4) & (np.linalg.norm(chroma - bg_chroma, axis=2) < 9) & (dist < 70)
    fg = (dist > thr) & ~shadow
    if pred_map is not None:
        fg |= (pred_map != 0) & (dist > thr * 0.6)
    fg = _dilate(_erode(fg, 3), 3)

    labels, n = _components_lowres(_dilate(fg, 7))
    comps = []
    for i in range(1, n + 1):
        cm = (labels == i) & fg
        area = int(cm.sum())
        if area < total * 0.004:
            continue
        holes = _fill_holes_lowres(cm)
        # holes that look like the backdrop (bag handles, gaps) stay transparent
        hole_keep = dist > thr
        if pred_map is not None:
            hole_keep |= pred_map != 0
        cm = cm | (holes & hole_keep)
        cls = 0
        if pred_map is not None:
            votes = np.bincount(pred_map[cm], minlength=18)
            votes[0] = 0
            if votes.sum() > area * 0.15:
                cls = int(votes.argmax())
        comps.append((cls, cm))

    # a pair of shoes is one item
    shoe = [m for c, m in comps if c == 15]
    comps = [(c, m) for c, m in comps if c != 15]
    if shoe:
        comps.append((15, np.logical_or.reduce(shoe)))

    order = {"tops": 0, "outerwear": 1, "one_piece": 2, "bottoms": 3, "shoes": 4, "accessories": 5}
    comps.sort(key=lambda cm: (order[_FLATLAY_CLASS_TO_CAT.get(cm[0], ("accessories",))[0]], -cm[1].sum()))
    items = []
    used_keys: Dict[str, int] = {}
    for cls, m in comps:
        cat, sub, label = _FLATLAY_CLASS_TO_CAT.get(cls, ("accessories", "配饰", "单品"))
        key = {"tops": "upper", "bottoms": "pants", "one_piece": "dress", "shoes": "shoes"}.get(cat, "item")
        used_keys[key] = used_keys.get(key, 0) + 1
        if used_keys[key] > 1:
            key = f"{key}{used_keys[key]}"
        items.append(
            _make_segment_item(
                key, f"{label}（平铺图独立分割）", cat, sub, rgba_full, m, uid, orig_rel_url,
                total, 1.0, "平铺图背景分离 + FASHN 分类",
            )
        )
    return items


# FASHN human parser labels
_FASHN_PERSON = [1, 2, 12, 13, 14, 16]  # face, hair, arms, hands, legs, torso skin
_B2_PERSON = [2, 11, 12, 13, 14, 15]


def segment_outfit_photo_into_items(
    file_bytes: bytes, filename: str
) -> Dict[str, Any]:
    uid = uuid.uuid4().hex[:10]
    img = Image.open(io.BytesIO(file_bytes))
    img = ImageOps.exif_transpose(img)
    img.thumbnail((1200, 1200), Image.Resampling.LANCZOS)

    orig_filename = f"orig_{uid}.png"
    orig_path = IMAGES_DIR / "originals" / orig_filename
    img.convert("RGB").save(orig_path, format="PNG", optimize=True)
    orig_rel_url = own_image(f"/images/originals/{orig_filename}")

    rgba_full = np.array(img.convert("RGBA"))
    rgb_f = rgba_full[:, :, :3].astype(np.float32)
    total_pixels = rgba_full.shape[0] * rgba_full.shape[1]

    parse_res = _run_fashion_parser(Image.fromarray(rgba_full[:, :, :3]))
    segmented_items: List[Dict[str, Any]] = []

    person_ratio = 0.0
    if parse_res is not None:
        pred_map, _, sc = parse_res
        person_cls = _FASHN_PERSON if sc["neck"] is not None else _B2_PERSON
        person_ratio = float(np.isin(pred_map, person_cls).sum()) / total_pixels

    # ---- Flat lay / product shot: no person in frame -------------------------
    if parse_res is None or person_ratio < 0.004:
        segmented_items = _segment_flat_lay(
            img, rgba_full, parse_res[0] if parse_res is not None else None, uid, orig_rel_url
        )

    # ---- Worn outfit photo ---------------------------------------------------
    if not segmented_items and parse_res is not None and person_ratio >= 0.004:
        pred_map, upsampled_probs, sc = parse_res
        engine_label = sc["engine_name"]
        is_fashn = sc["neck"] is not None
        hands = [13] if is_fashn else []
        background = (pred_map == sc["bg"]) & (upsampled_probs[sc["bg"]] > 0.85)
        all_cloth_mask = np.isin(pred_map, sc["all_clothes"])

        scene_lum = 0.299 * rgb_f[:, :, 0] + 0.587 * rgb_f[:, :, 1] + 0.114 * rgb_f[:, :, 2]
        ambient_gain = 1.0
        if float(np.median(scene_lum)) < 95.0 and all_cloth_mask.sum() > 20:
            p92 = float(np.percentile(scene_lum[all_cloth_mask], 92))
            ambient_gain = max(1.0, min(1.38, 225.0 / max(110.0, p92)))

        warm = rgb_f[:, :, 0] > rgb_f[:, :, 2] + 12
        hand_rim = _dilate(np.isin(pred_map, hands + sc["arms"]), 9) & warm

        near_bg = _dilate(background, 11)

        def clean(raw: np.ndarray, fill: bool = False) -> np.ndarray:
            smooth = _clean_and_fill_garment_mask(raw, fill_holes=fill)
            # full-res detail only against background; parser noise between
            # garments / skin is smoothed away
            m = np.where(near_bg, _refine_mask_fullres(raw, smooth), smooth)
            return _trim_background_fringe(rgba_full[:, :, :3], m, background)

        # 1. Upper garment: skin-rim cleanup, hood/collar LaMa, occlusion completion
        top_c, scarf_c = sc["top"], sc["scarf"]
        upper_prob = upsampled_probs[top_c] + upsampled_probs[scarf_c]
        other_prob = sum(
            upsampled_probs[oc] for oc in [sc["bg"], sc["face"], sc["hair"], sc["pants"], sc["bag"]] + sc["arms"] + hands
        )
        raw_upper = np.isin(pred_map, [top_c, scarf_c]) | ((upper_prob > 0.35) & (upper_prob > other_prob))
        skin_prob = upsampled_probs[sc["face"]] + (upsampled_probs[sc["neck"]] if sc["neck"] is not None else 0.0)
        is_warm_skin = _dilate(skin_prob > 0.05, 11) & (rgb_f[:, :, 0] > rgb_f[:, :, 2] + 9)
        upper_mask = clean(raw_upper & ~is_warm_skin)
        upper_ratio = float(upper_mask.sum()) / total_pixels
        if upper_ratio >= 0.008:
            up_rgba, up_mask = _inpaint_hood_and_collar_with_lama(
                rgba_full, upper_mask, pred_map, upsampled_probs, face_cls=sc["face"], neck_cls=sc["neck"]
            )
            up_mask &= ~hand_rim
            occ = np.isin(pred_map, hands + [sc["hair"], sc["bag"]]) | hand_rim
            up_rgba, up_mask, n_fix = _complete_occluded_garment(up_rgba, up_mask, occ, background, vertical=False)
            segmented_items.append(
                _make_segment_item(
                    "upper", "上装单品" + ("（遮挡已补全）" if n_fix else ""), "tops", "上衣",
                    up_rgba, up_mask, uid, orig_rel_url, total_pixels, ambient_gain, engine_label,
                )
            )

        # 2. Lower garments & dresses with silhouette + LaMa completion
        lower_occ = np.isin(pred_map, hands + sc["arms"] + [sc["bag"]]) | hand_rim
        lower_specs = [
            ("pants", sc["pants"], "bottoms", "裤装", "下装裤子"),
            ("skirt", sc["skirt"], "bottoms", "半身裙", "半身裙"),
            ("dress", sc["dress"], "one_piece", "连衣裙", "连身裙装"),
        ]
        for key, cls, cat, sub, label in lower_specs:
            prob = upsampled_probs[cls]
            raw = (pred_map == cls) | ((prob > 0.38) & (prob > upsampled_probs[sc["bg"]] + upsampled_probs[sc["bag"]]))
            if float(raw.sum()) / total_pixels < 0.008:
                continue
            m = clean(raw) & ~hand_rim
            if cat == "bottoms":
                m = _smooth_top_contour(m)
            if float(m.sum()) / total_pixels < 0.008:
                continue
            c_rgba, c_mask, n_fix = _complete_occluded_garment(rgba_full, m, lower_occ, background, vertical=True)
            segmented_items.append(
                _make_segment_item(
                    key, label + ("（遮挡已补全）" if n_fix else ""), cat, sub,
                    c_rgba, c_mask, uid, orig_rel_url, total_pixels, ambient_gain, engine_label,
                )
            )

        # 3. Shoes, bag, hat — kept as seen, with background-coloured holes left open
        for key, cls_list, min_r, cat, sub, label in [
            ("shoes", sc["shoes"], 0.004, "shoes", "鞋履", "鞋履单品"),
            ("bag", [sc["bag"]], 0.008, "accessories", "包袋", "包袋配饰"),
            ("hat", [sc["hat"]], 0.004, "accessories", "帽子", "帽子配饰"),
        ]:
            raw = np.isin(pred_map, cls_list)
            if float(raw.sum()) / total_pixels < min_r:
                continue
            m = clean(raw)
            m |= _fill_holes_lowres(m) & ~background
            if float(m.sum()) / total_pixels < min_r:
                continue
            segmented_items.append(
                _make_segment_item(key, label, cat, sub, rgba_full, m, uid, orig_rel_url, total_pixels, ambient_gain, engine_label)
            )

    if not segmented_items:
        cut_img = _run_u2netp_salient_matting(Image.fromarray(rgba_full[:, :, :3]))
        if cut_img is None:
            cut_img = img.convert("RGBA")
        cut_fname = f"cut_{uid}_main.png"
        cut_img.save(IMAGES_DIR / "cutouts" / cut_fname, format="PNG", optimize=True)
        colors = extract_garment_colors(cut_img, ambient_gain=1.0)
        segmented_items.append(
            {
                "part_key": "main",
                "part_label": "主体单品",
                "name": f"{colors['primary_color']}质感单品",
                "category": "tops",
                "original_image_path": orig_rel_url,
                "cutout_image_path": own_image(f"/images/cutouts/{cut_fname}"),
                "area_ratio": 100.0,
                **_CATEGORY_DEFAULTS["tops"],
                "sub_category": "质感单品",
                "style_tags": ["极简智性 (Clean Fit)"],
                "occasions": ["日常通勤", "周末休闲"],
                "ai_description": f"以{colors['primary_color']}为主色调的单品，已通过神经网络剥离背景。",
                "ai_source": "U2Net-P 神经网络抠图",
                **colors,
            }
        )

    # Dark / night shots make pixel colours unreliable; the vision tagger uses this flag
    scene_dark = float(np.median(rgb_f.mean(axis=2))) < 95.0
    for it in segmented_items:
        it["scene_dark"] = scene_dark

    primary_item = segmented_items[0]
    return {
        "original_image_path": orig_rel_url,
        "cutout_image_path": primary_item["cutout_image_path"],
        "is_multi_garment": len(segmented_items) > 1,
        "segmented_items": segmented_items,
        **primary_item,
    }


def process_uploaded_garment_image(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    return segment_outfit_photo_into_items(file_bytes, filename)


# ---------------------------------------------------------------------------
# Interactive point-prompt segmentation (MobileSAM)
# ---------------------------------------------------------------------------
import base64 as _b64
import re as _re
from collections import OrderedDict

SAM_ENCODER_PATH = MODELS_DIR / "mobile_sam_image_encoder.onnx"
SAM_DECODER_PATH = MODELS_DIR / "sam_mask_decoder_multi.onnx"
_SAM_SESSIONS: Dict[str, Any] = {}
_SAM_EMBED_CACHE: "OrderedDict[str, Tuple[np.ndarray, float, Tuple[int, int]]]" = OrderedDict()
_ORIGINAL_RE = _re.compile(r"^/images/originals/[A-Za-z0-9_\-]+\.(png|jpg|jpeg|webp)$")


def sam_available() -> bool:
    return SAM_ENCODER_PATH.exists() and SAM_DECODER_PATH.exists()


def _sam_sessions():
    if not _SAM_SESSIONS:
        import onnxruntime as ort

        _SAM_SESSIONS["enc"] = ort.InferenceSession(str(SAM_ENCODER_PATH), providers=["CPUExecutionProvider"])
        _SAM_SESSIONS["dec"] = ort.InferenceSession(str(SAM_DECODER_PATH), providers=["CPUExecutionProvider"])
    return _SAM_SESSIONS["enc"], _SAM_SESSIONS["dec"]


def resolve_original_path(rel: str) -> Path:
    """Only allow files inside images/originals (the path comes from the browser)."""
    if not _ORIGINAL_RE.match(rel or ""):
        raise ValueError("非法的原图路径")
    p = IMAGES_DIR / "originals" / rel.rsplit("/", 1)[1]
    if not p.exists():
        raise FileNotFoundError("原图不存在")
    return p


def _sam_embedding(rel: str) -> Tuple[np.ndarray, float, Tuple[int, int]]:
    if rel in _SAM_EMBED_CACHE:
        _SAM_EMBED_CACHE.move_to_end(rel)
        return _SAM_EMBED_CACHE[rel]
    enc, _ = _sam_sessions()
    img = Image.open(resolve_original_path(rel)).convert("RGB")
    w, h = img.size
    scale = 1024.0 / max(w, h)
    resized = img.resize((int(round(w * scale)), int(round(h * scale))), Image.Resampling.BILINEAR)
    emb = enc.run(None, {"input_image": np.asarray(resized, dtype=np.float32)})[0]
    _SAM_EMBED_CACHE[rel] = (emb, scale, (h, w))
    while len(_SAM_EMBED_CACHE) > 6:
        _SAM_EMBED_CACHE.popitem(last=False)
    return _SAM_EMBED_CACHE[rel]


_SAM_PARSE_CACHE: "OrderedDict[str, Optional[np.ndarray]]" = OrderedDict()


def _cached_parse(rel: str) -> Optional[np.ndarray]:
    if rel not in _SAM_PARSE_CACHE:
        res = _run_fashion_parser(Image.open(resolve_original_path(rel)).convert("RGB"))
        _SAM_PARSE_CACHE[rel] = res[0] if res is not None else None
        while len(_SAM_PARSE_CACHE) > 6:
            _SAM_PARSE_CACHE.popitem(last=False)
    return _SAM_PARSE_CACHE[rel]


def sam_candidates(rel: str, points: List[Dict[str, float]]) -> List[np.ndarray]:
    """
    points: [{"x": 0..1, "y": 0..1, "label": 1 (include) | 0 (exclude)}]
    Returns SAM's candidate masks, most garment-like first.
    """
    emb, scale, (h, w) = _sam_embedding(rel)
    _, dec = _sam_sessions()
    coords = [[float(p["x"]) * w * scale, float(p["y"]) * h * scale] for p in points] + [[0.0, 0.0]]
    labels = [1.0 if int(p.get("label", 1)) else 0.0 for p in points] + [-1.0]
    masks, iou, _ = dec.run(
        None,
        {
            "image_embeddings": emb,
            "point_coords": np.array([coords], dtype=np.float32),
            "point_labels": np.array([labels], dtype=np.float32),
            "mask_input": np.zeros((1, 1, 256, 256), dtype=np.float32),
            "has_mask_input": np.zeros(1, dtype=np.float32),
            "orig_im_size": np.array([h, w], dtype=np.float32),
        },
    )
    cands = [masks[0, i] > 0.0 for i in range(masks.shape[1])]
    pred = _cached_parse(rel)
    scored = []
    for i, m in enumerate(cands):
        if m.sum() < 50:
            continue
        sc = float(iou[0, i])
        if pred is not None:
            cls = pred[m]
            skin = float(np.isin(cls, _FASHN_PERSON).mean())
            fg = cls[cls != 0]
            purity = float(np.bincount(fg).max() / len(fg)) if len(fg) else 0.0
            # a garment = mostly one clothing class, little skin/hair
            # (a whole-person mask mixes top + pants + face)
            sc += 0.6 * purity - 0.8 * skin
        scored.append((sc, i, m))
    scored.sort(key=lambda t: -t[0])
    # drop near-duplicates so "换个范围" always shows something different
    out: List[np.ndarray] = []
    for _, _, m in scored:
        if all((m & o).sum() / max(1, (m | o).sum()) < 0.9 for o in out):
            out.append(m)
    return out or [cands[int(np.argmax(iou[0]))]]


def sam_segment(rel: str, points: List[Dict[str, float]], variant: int = 0) -> np.ndarray:
    cands = sam_candidates(rel, points)
    return cands[variant % len(cands)]


def sam_preview_png(rel: str, points: List[Dict[str, float]], variant: int = 0, max_side: int = 640) -> Dict[str, Any]:
    cands = sam_candidates(rel, points)
    mask = cands[variant % len(cands)]
    h, w = mask.shape
    overlay = np.zeros((h, w, 4), dtype=np.uint8)
    overlay[mask] = (196, 112, 75, 120)  # terracotta tint
    edge = mask & ~_erode(mask, 5)
    overlay[edge] = (196, 112, 75, 255)
    im = Image.fromarray(overlay)
    im.thumbnail((max_side, max_side), Image.Resampling.NEAREST)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return {
        "mask_png": "data:image/png;base64," + _b64.b64encode(buf.getvalue()).decode(),
        "area_ratio": round(float(mask.mean()) * 100, 1),
        "num_variants": len(cands),
    }


def extract_manual_garment(rel: str, points: List[Dict[str, float]], variant: int = 0) -> Dict[str, Any]:
    """Turn a SAM selection into a wardrobe item: clean edges, complete occlusions, cut out, colours."""
    mask = sam_segment(rel, points, variant)
    if mask.sum() < 200:
        raise ValueError("选区太小，请在衣物上多点几下")
    img = Image.open(resolve_original_path(rel)).convert("RGB")
    rgba = np.array(img.convert("RGBA"))
    rgb_f = rgba[:, :, :3].astype(np.float32)
    total = mask.size
    m = _refine_mask_fullres(mask, _clean_and_fill_garment_mask(mask, fill_holes=False))

    n_fix = 0
    parse_res = _run_fashion_parser(img)
    if parse_res is not None:
        pred_map, probs, sc = parse_res
        background = (pred_map == sc["bg"]) & (probs[sc["bg"]] > 0.85)
        m = _trim_background_fringe(rgba[:, :, :3], m, background)
        hands = [13] if sc["neck"] is not None else []
        occ = np.isin(pred_map, hands + sc["arms"] + [sc["hair"], sc["bag"]]) & ~mask
        rgba, m, n_fix = _complete_occluded_garment(rgba, m, occ, background, vertical=False)
    m |= _fill_holes_lowres(m) & _erode(m, 1) if m.any() else m

    # guess a category from the parser for the default label (vision model refines it)
    category, sub = "tops", "上衣"
    if parse_res is not None:
        votes = np.bincount(parse_res[0][mask], minlength=18)
        votes[0] = 0
        cls = int(votes.argmax()) if votes.sum() else 3
        category, sub, _ = _FLATLAY_CLASS_TO_CAT.get(cls, ("tops", "上衣", ""))

    uid = rel.rsplit("/", 1)[1].split(".")[0].replace("orig_", "")
    key = f"manual{uuid.uuid4().hex[:6]}"
    item = _make_segment_item(
        key, "手动点选" + ("（遮挡已补全）" if n_fix else ""), category, sub,
        rgba, m, uid, rel, total, 1.0, "MobileSAM 点选分割",
    )
    item["scene_dark"] = float(np.median(rgb_f.mean(axis=2))) < 95.0
    return item
