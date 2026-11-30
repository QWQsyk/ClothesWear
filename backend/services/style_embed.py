"""
FashionCLIP style signal (optional).

Embeds each garment's picture with FashionCLIP (ONNX, CPU) and the user's
preferred styles as English text prompts, then turns that into two small score
terms for the rule engine:

* item bonus  - how close a garment looks to the user's preferred styles
* pair bonus  - how stylistically coherent the clothing pieces of a look are

Everything is z-scored against the user's own wardrobe so the weights stay
meaningful whatever the raw CLIP similarity range is. If the model file or
onnxruntime/tokenizers are missing, every function returns empty results and
recommendations work exactly as before.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import numpy as np
from PIL import Image

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parents[2]
IMAGES_DIR = BASE_DIR / "data" / "images"
MODEL_DIR = BASE_DIR / "data" / "models" / "fashion-clip"
CACHE_FILE = BASE_DIR / "data" / "embeddings" / "fashion_clip.npz"

ITEM_WEIGHT = 0.7   # per standard deviation of style match (tuned: higher weights cut variety)
PAIR_WEIGHT = 1.0   # per standard deviation of look coherence
CLIP_Z = 2.0
TASTE_WEIGHT = 1.5  # per standard deviation of "looks like what you liked", at full confidence
TASTE_FULL_AT = 12
CATEGORY_MAX = 1.5  # cap on the learned whole-category offset  # feedback-weighted items needed for full confidence

# CLIP's text tower only understands English: describe each style option.
STYLE_PROMPTS = [
    (("极简", "Clean Fit", "智性"), "a minimalist clean-fit outfit with simple neutral pieces"),
    (("法式", "松弛"), "a relaxed effortless French chic outfit"),
    (("静奢", "老钱", "Quiet Luxury"), "a quiet luxury old money outfit, cashmere and tailoring"),
    (("雅痞", "通勤"), "a smart preppy city commute outfit"),
    (("知识分子",), "an intellectual academic outfit, knitwear and shirts"),
    (("CityBoy", "CityGirl", "日系"), "a Japanese city boy layered casual outfit"),
    (("复古",), "a warm vintage retro outfit with textured fabrics"),
    (("韩系",), "a soft Korean minimal casual outfit"),
    (("街头",), "a streetwear outfit"),
    (("工装",), "a workwear utility outfit"),
    (("运动",), "a sporty athleisure outfit"),
    (("甜美",), "a sweet feminine outfit"),
]

_lock = threading.Lock()
_session = None
_tokenizer = None
_input_names: List[str] = []
_text_cache: Dict[str, np.ndarray] = {}


def available() -> bool:
    if not (MODEL_DIR / "model.onnx").exists() or not (MODEL_DIR / "tokenizer.json").exists():
        return False
    try:
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
    except ImportError:
        return False
    return True


def _load() -> bool:
    global _session, _tokenizer, _input_names
    if _session is not None:
        return True
    if not available():
        return False
    with _lock:
        if _session is None:
            import onnxruntime as ort
            from tokenizers import Tokenizer

            tok = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
            tok.enable_truncation(77)
            tok.enable_padding(length=77, pad_id=49407)
            sess = ort.InferenceSession(str(MODEL_DIR / "model.onnx"), providers=["CPUExecutionProvider"])
            _input_names = [i.name for i in sess.get_inputs()]
            _tokenizer, _session = tok, sess
    return True


def _preprocess(path: Path) -> np.ndarray:
    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img)
    img = img.convert("RGB")
    w, h = img.size
    s = 224 / min(w, h)
    img = img.resize((max(224, round(w * s)), max(224, round(h * s))), Image.BICUBIC)
    w, h = img.size
    left, top = (w - 224) // 2, (h - 224) // 2
    img = img.crop((left, top, left + 224, top + 224))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - np.array([0.48145466, 0.4578275, 0.40821073], np.float32)) / np.array(
        [0.26862954, 0.26130258, 0.27577711], np.float32)
    return arr.transpose(2, 0, 1)


def _run(pixel_values: np.ndarray, texts: List[str]) -> Dict[str, np.ndarray]:
    enc = _tokenizer.encode_batch(texts)
    feeds = {
        "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
        "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
        "pixel_values": pixel_values.astype(np.float32),
    }
    names = [o.name for o in _session.get_outputs()]
    outs = _session.run(None, {k: v for k, v in feeds.items() if k in _input_names})
    return dict(zip(names, outs))


def _norm(v: np.ndarray) -> np.ndarray:
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-8)


def _image_path(g: Any) -> Optional[Path]:
    rel = (g.cutout_image_path or g.original_image_path or "")
    if not rel.startswith("/images/"):
        return None
    p = IMAGES_DIR / rel[len("/images/"):]
    return p if p.exists() else None


def _cache_key(p: Path) -> str:
    st = p.stat()
    return f"{p.name}:{int(st.st_mtime)}:{st.st_size}"


def garment_vectors(garments: Iterable[Any]) -> Dict[int, np.ndarray]:
    """Unit image embeddings per garment id; missing ones are computed and cached."""
    if not _load():
        return {}
    cache: Dict[int, tuple] = {}
    if CACHE_FILE.exists():
        try:
            d = np.load(CACHE_FILE, allow_pickle=False)
            cache = {int(i): (str(k), v) for i, k, v in zip(d["ids"], d["keys"], d["vecs"])}
        except Exception:
            cache = {}
    todo, out = [], {}
    for g in garments:
        p = _image_path(g)
        if not p:
            continue
        key = _cache_key(p)
        hit = cache.get(g.id)
        if hit and hit[0] == key:
            out[g.id] = hit[1]
        else:
            todo.append((g.id, p, key))
    for i in range(0, len(todo), 16):
        batch = todo[i:i + 16]
        pix = []
        ok = []
        for gid, p, key in batch:
            try:
                pix.append(_preprocess(p))
                ok.append((gid, key))
            except Exception as exc:  # unreadable image: just skip it
                log.warning("fashion-clip: cannot read %s: %s", p, exc)
        if not pix:
            continue
        res = _run(np.stack(pix), ["a photo"] * 1)
        vecs = _norm(res["image_embeds"])
        for (gid, key), v in zip(ok, vecs):
            out[gid] = v
            cache[gid] = (key, v)
    if todo and cache:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        ids = sorted(cache)
        np.savez(CACHE_FILE, ids=np.array(ids), keys=np.array([cache[i][0] for i in ids]),
                 vecs=np.stack([cache[i][1] for i in ids]).astype(np.float32))
    return out


def text_vectors(texts: List[str]) -> np.ndarray:
    if not texts or not _load():
        return np.zeros((0, 512), np.float32)
    missing = [t for t in texts if t not in _text_cache]
    if missing:
        res = _run(np.zeros((1, 3, 224, 224), np.float32), missing)
        for t, v in zip(missing, _norm(res["text_embeds"])):
            _text_cache[t] = v
    return np.stack([_text_cache[t] for t in texts])


def style_prompts(preferred_styles: Iterable[str]) -> List[str]:
    out: List[str] = []
    for s in preferred_styles or []:
        for keys, prompt in STYLE_PROMPTS:
            if any(k.lower() in (s or "").lower() for k in keys) and prompt not in out:
                out.append(prompt)
    return out


def _dot(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    # numpy 2.0 + macOS Accelerate raises spurious divide/overflow warnings on matmul
    with np.errstate(all="ignore"):
        return a @ b


def _z(x: np.ndarray) -> np.ndarray:
    sd = float(x.std())
    return np.zeros_like(x) if sd < 1e-6 else (x - x.mean()) / sd


def taste_bonus(vecs: Dict[int, np.ndarray], cats: Dict[int, str], feedback: Dict[int, float]) -> Dict[int, float]:
    """Generalise item feedback to look-alike items.

    Vectors are centred per category first (otherwise "is a shoe" dominates every
    direction), then the taste direction is the feedback-weighted mean of the
    liked items minus that of the disliked ones. Every item is scored by its
    projection on that direction, z-scored, and scaled by how much feedback exists.
    """
    ids = [i for i in sorted(vecs) if i in cats]
    if len(ids) < 5 or not feedback:
        return {}
    mat = np.stack([vecs[i] for i in ids]).astype(np.float64)
    for c in set(cats[i] for i in ids):
        rows = [k for k, i in enumerate(ids) if cats[i] == c]
        mat[rows] -= mat[rows].mean(axis=0)
    mat = _norm(mat)
    w = np.array([feedback.get(i, 0.0) for i in ids])
    if not np.any(w):
        return {}
    pos, neg = np.clip(w, 0, None), np.clip(-w, 0, None)
    direction = np.zeros(mat.shape[1])
    if pos.sum() > 0:
        direction += _dot(pos, mat) / pos.sum()
    if neg.sum() > 0:
        direction -= _dot(neg, mat) / neg.sum()
    if np.linalg.norm(direction) < 1e-6:
        return {}
    direction = _norm(direction)
    confidence = min(1.0, float(np.abs(w).sum()) / TASTE_FULL_AT)
    z = np.clip(_z(_dot(mat, direction)), -CLIP_Z, CLIP_Z)
    # Centring removes "likes / avoids this whole category" (e.g. never wears dresses),
    # so add that back as a per-category offset from the mean feedback of its rated items.
    cat_bias: Dict[str, float] = {}
    for c in set(cats[i] for i in ids):
        fb = [feedback[i] for i in ids if cats[i] == c and i in feedback]
        if len(fb) >= 2:
            cat_bias[c] = max(-CATEGORY_MAX, min(CATEGORY_MAX, 0.5 * float(np.mean(fb))))
    return {i: round(float(TASTE_WEIGHT * confidence * v + cat_bias.get(cats[i], 0.0)), 3) for i, v in zip(ids, z)}


def style_signal(garments: List[Any], preferred_styles: Iterable[str],
                 feedback: Optional[Dict[int, float]] = None) -> Dict[str, Any]:
    """{"item": {gid: bonus}, "vecs": {gid: unit vec}, "pair_mu", "pair_sd"} or {} when unavailable.

    item bonus = closeness to the preferred style words + closeness to items the user liked."""
    try:
        vecs = garment_vectors(garments)
    except Exception as exc:
        log.warning("fashion-clip disabled: %s", exc)
        return {}
    if len(vecs) < 3:
        return {}
    ids = sorted(vecs)
    mat = np.stack([vecs[i] for i in ids]).astype(np.float64)  # float32 matmul warns spuriously on macOS numpy 2
    item: Dict[int, float] = {}
    prompts = style_prompts(preferred_styles)
    if prompts:
        target = _norm(text_vectors(prompts).astype(np.float64).mean(axis=0))
        z = np.clip(_z(_dot(mat, target)), -CLIP_Z, CLIP_Z)
        item = {gid: round(float(ITEM_WEIGHT * v), 3) for gid, v in zip(ids, z)}
    cats = {g.id: g.category for g in garments}
    taste = taste_bonus(vecs, cats, feedback or {})
    for gid, v in taste.items():
        item[gid] = round(item.get(gid, 0.0) + v, 3)
    clothing = [k for k, gid in enumerate(ids) if cats.get(gid) != "accessories"]
    sims = _dot(mat[clothing], mat[clothing].T)
    tri = sims[np.triu_indices(len(clothing), 1)]
    return {"item": item, "vecs": vecs, "pair_mu": float(tri.mean()), "pair_sd": float(tri.std() or 1.0),
            "cats": cats, "taste": taste}


def pair_bonus(signal: Optional[Dict[str, Any]], ids: List[int]) -> float:
    """Coherence of the clothing pieces (accessories excluded), in weighted standard deviations."""
    if not signal or "vecs" not in signal:
        return 0.0
    vecs, cats = signal["vecs"], signal.get("cats") or {}
    vs = [vecs[i] for i in ids if i in vecs and cats.get(i) != "accessories"]
    if len(vs) < 2:
        return 0.0
    m = np.stack(vs).astype(np.float64)
    sims = _dot(m, m.T)[np.triu_indices(len(vs), 1)]
    z = (float(sims.mean()) - signal["pair_mu"]) / signal["pair_sd"]
    return PAIR_WEIGHT * max(-CLIP_Z, min(CLIP_Z, z))
