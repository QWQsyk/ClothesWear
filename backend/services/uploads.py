"""
Upload limits: file size, real-image check, per-account storage and wardrobe size.

Admins are exempt from the per-account limits (it's their server); everyone shares the size cap.
"""
from __future__ import annotations

import io
import os

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from ..auth import current_user_id
from ..database import IMAGES_DIR
from ..models import Garment, ImageAsset, User

Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse decompression bombs early (≈ 7700×7700)


def max_upload_bytes() -> int:
    return int(float(os.getenv("CW_MAX_UPLOAD_MB", "15")) * 1024 * 1024)


def _limit(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


async def read_image_upload(file: UploadFile) -> bytes:
    """Read an uploaded image, refusing oversized or non-image files."""
    cap = max_upload_bytes()
    data = await file.read(cap + 1)
    if not data:
        raise HTTPException(status_code=400, detail="上传文件为空")
    if len(data) > cap:
        raise HTTPException(status_code=413, detail=f"图片太大了，请上传 {cap // (1024 * 1024)}MB 以内的照片")
    try:
        with Image.open(io.BytesIO(data)) as im:
            # Pillow only raises above 2x MAX_IMAGE_PIXELS (below that it just warns), so check
            # ourselves: a tiny PNG can claim 100M+ pixels and take gigabytes to decode later.
            w, h = im.size
            too_big = w * h > Image.MAX_IMAGE_PIXELS
            if not too_big:
                im.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError):
        raise HTTPException(status_code=400, detail="无法识别这张图片，请上传 JPG / PNG / WebP 格式的照片")
    if too_big:
        raise HTTPException(status_code=413, detail="图片像素太大了，请上传 6000 万像素以内的照片")
    return data


def _is_admin(db: Session, uid: int) -> bool:
    u = db.query(User).filter(User.id == uid).first()
    return bool(u and u.is_admin)


def storage_used_bytes(db: Session, uid: int) -> int:
    total = 0
    for (path,) in db.query(ImageAsset.path).filter(ImageAsset.user_id == uid):
        p = IMAGES_DIR / path[len("/images/"):]
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return total


def check_storage(db: Session) -> None:
    """Before writing new images for the caller: 413 once their space is used up."""
    uid = current_user_id()
    if uid is None or _is_admin(db, uid):
        return
    cap_mb = _limit("CW_MAX_STORAGE_MB", 500)
    if storage_used_bytes(db, uid) >= cap_mb * 1024 * 1024:
        raise HTTPException(status_code=413,
                            detail=f"你的图片空间（{cap_mb}MB）已用完，删掉一些不穿的衣服或旧照片后再上传")


def check_garment_count(db: Session) -> None:
    uid = current_user_id()
    if uid is None or _is_admin(db, uid):
        return
    cap = _limit("CW_MAX_GARMENTS", 500)
    if db.query(Garment).count() >= cap:  # scoped to the caller
        raise HTTPException(status_code=413, detail=f"衣橱最多 {cap} 件单品，先整理掉一些再添加吧")
