"""
Who may see which file under /images.

A file is visible to a user when either
  * it was written while that user was logged in (``own_image`` records it at write time:
    uploads, cutouts, try-on results, virtual models — including ones not saved to a row yet), or
  * one of the user's own rows points at it (garment photos, outfit try-ons, model photo,
    body photos). This covers files from before accounts existed and shared demo images;
    a hit is recorded so the next request is a single lookup.

Everything else is a 404, including for admins: other people's photos stay theirs.
"""
from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import current_user_id
from ..database import IMAGES_DIR, SessionLocal
from ..models import Garment, ImageAsset, Outfit, TryOnSettings, UserProfile

_HIDDEN = {"_trash", "_thumbs"}  # _thumbs: cached thumbnails, served via thumbnail()


def resolve(rel: str) -> Optional[Path]:
    """Map 'cutouts/x.png' to a file under IMAGES_DIR; None for traversal, hidden folders or missing files."""
    rel = rel.lstrip("/")
    if not rel or rel.split("/", 1)[0] in _HIDDEN:
        return None
    root = IMAGES_DIR.resolve()
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file():
        return None
    return p


def _record(db: Session, url: str, user_id: int) -> None:
    if db.query(ImageAsset).filter(ImageAsset.path == url, ImageAsset.user_id == user_id).first():
        return
    db.add(ImageAsset(path=url, user_id=user_id))
    try:
        db.commit()
    except IntegrityError:  # a parallel request recorded it first
        db.rollback()


def own_image(url: str, user_id: Optional[int] = None) -> str:
    """Mark a freshly written '/images/...' file as the current user's. Returns the url unchanged."""
    uid = user_id if user_id is not None else current_user_id()
    if uid is None or not url or not url.startswith("/images/"):
        return url  # scripts / startup: rows that reference the file grant access later
    db = SessionLocal()
    try:
        _record(db, url, uid)
    finally:
        db.close()
    return url


def _referenced_by_own_rows(db: Session, url: str) -> bool:
    """Runs inside the user's scope, so these queries only see the caller's rows."""
    if db.query(Garment.id).filter(or_(Garment.original_image_path == url,
                                       Garment.cutout_image_path == url)).first():
        return True
    if db.query(Outfit.id).filter(Outfit.tryon_image_path == url).first():
        return True
    if db.query(TryOnSettings.id).filter(TryOnSettings.model_image_path == url).first():
        return True
    for (photos,) in db.query(UserProfile.body_photos).all():
        if any(isinstance(p, dict) and p.get("url") == url for p in (photos or [])):
            return True
    return False


# (user_id, url) -> time it was allowed. A page shows dozens of images; this skips the DB for repeats.
_ALLOWED: "dict[tuple, float]" = {}
_ALLOWED_TTL = 600.0
_ALLOWED_MAX = 20000


def _cached_allow(user_id: int, url: str) -> bool:
    t = _ALLOWED.get((user_id, url))
    return t is not None and time.monotonic() - t < _ALLOWED_TTL


def _remember_allow(user_id: int, url: str) -> None:
    if len(_ALLOWED) >= _ALLOWED_MAX:
        _ALLOWED.clear()
    _ALLOWED[(user_id, url)] = time.monotonic()


def can_view(db: Session, url: str, user_id: Optional[int]) -> bool:
    if user_id is None:  # system scope (tests/scripts): anything a row points at
        return _referenced_by_own_rows(db, url)
    if _cached_allow(user_id, url):
        return True
    if _can_view_db(db, url, user_id):
        _remember_allow(user_id, url)
        return True
    return False


def _can_view_db(db: Session, url: str, user_id: int) -> bool:
    if db.query(ImageAsset.path).filter(ImageAsset.path == url, ImageAsset.user_id == user_id).first():
        return True
    if _referenced_by_own_rows(db, url):
        _record(db, url, user_id)
        return True
    return False


def ensure_viewable(db: Session, url: Optional[str]) -> None:
    """
    Reject a client-supplied '/images/...' path the caller can't see. Without this, saving a row
    that points at someone else's file would grant access to it via the reference rule above.
    """
    from fastapi import HTTPException

    if not url:
        return
    uid = current_user_id()
    if not url.startswith("/images/") or not can_view(db, url, uid):
        if uid is None and url.startswith("/images/"):
            return  # system scope (scripts / tests)
        raise HTTPException(status_code=400, detail="图片不存在或无权使用")


THUMB_WIDTH = 500  # list cards are ~250px wide; 2x for retina screens
# sizes the frontend may ask for with ?w= (a fixed set, so nobody can fill the disk with variants)
THUMB_WIDTHS = (200, 320, 500, 800, 1200)


def thumb_width(requested: int) -> int:
    """Smallest allowed width that is at least the requested one."""
    return next((w for w in THUMB_WIDTHS if w >= requested), THUMB_WIDTHS[-1])


def thumbnail(src: Path, width: int = THUMB_WIDTH) -> Path:
    """WebP thumbnail of an image (transparency kept), generated once and cached under _thumbs/."""
    from PIL import Image

    width = thumb_width(width)
    rel = src.relative_to(IMAGES_DIR.resolve())
    sub = "" if width == THUMB_WIDTH else f"w{width}/"  # 500px keeps its original cache location
    out = IMAGES_DIR / "_thumbs" / f"{sub}{rel.with_suffix('.webp')}"
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
        im.thumbnail((width, width * 2), Image.Resampling.LANCZOS)  # never upscales
        tmp = out.with_suffix(f".{uuid.uuid4().hex[:8]}.tmp.webp")  # unique: two first requests may race
        im.save(tmp, "WEBP", quality=82, method=4)  # method 6 is ~5x slower for ~2% smaller files
    tmp.replace(out)  # atomic: a parallel request never sees a half-written file
    return out
