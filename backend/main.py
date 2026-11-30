from __future__ import annotations

import os
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, SessionLocal, engine, get_db
from .auth import ensure_local_user, local_mode, require_admin, require_user, seed_keys_from_env, system_scope
from .models import User
from .services.image_access import THUMB_WIDTH, can_view, resolve, thumbnail
from .routers import admin, auth, calendar, keys, rating, settings, stylist, tryon, wardrobe
from .migrations import ensure_columns
from .services.secret_box import encrypt_existing
from .seed_demo import ensure_default_records


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_columns(engine)
    encrypt_existing(engine)  # API keys from before encryption at rest
    db = SessionLocal()
    try:
        with system_scope():
            ensure_default_records(db, force_reseed_demo=False)
        if local_mode():
            seed_keys_from_env(db, ensure_local_user(db))
    finally:
        db.close()
    yield


app = FastAPI(
    title="ClothesWear Editorial Wardrobe & AI Stylist API",
    version="1.0.0",
    lifespan=lifespan,
)

@app.middleware("http")
async def reject_huge_bodies(request: Request, call_next):
    """Refuse oversized uploads before they are spooled to disk (a reverse proxy should cap this too)."""
    from fastapi.responses import JSONResponse
    from .services.uploads import max_upload_bytes

    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > max_upload_bytes() + 1024 * 1024:
        return JSONResponse({"detail": "上传内容太大"}, status_code=413)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    # same-origin through the Next.js proxy; list extra origins explicitly when deploying
    allow_origins=[o for o in os.getenv("CW_CORS_ORIGINS", "http://localhost:3000").split(",") if o],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/images/{rel:path}", include_in_schema=False)
def serve_image(rel: str, request: Request, thumb: bool = False, w: int = 0,
                user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Photos are private: only the account that owns (or references) a file can load it.
    ``?thumb=1`` (500px) or ``?w=<width>`` returns a small WebP version, same access rule as the original."""
    path = resolve(rel)
    allowed = path is not None and can_view(db, "/images/" + rel.lstrip("/"), user.id)
    db.close()  # give the connection back now: thumbnailing and sending the file can take a while
    if not allowed:
        raise HTTPException(status_code=404, detail="Not found")
    if thumb or w > 0:
        try:
            path = thumbnail(path, w or THUMB_WIDTH)
        except Exception:  # unreadable image: fall back to the original rather than a broken card
            pass
    # private: browsers may cache it, shared proxies/CDNs must not
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


# every data router needs a logged-in user; queries are then scoped to that user (backend/auth.py)
_user = [Depends(require_user)]
app.include_router(auth.router)
app.include_router(wardrobe.router, dependencies=_user)
app.include_router(stylist.router, dependencies=_user)
app.include_router(calendar.router, dependencies=_user)
app.include_router(settings.router, dependencies=_user)
app.include_router(tryon.router, dependencies=_user)
app.include_router(keys.router, dependencies=_user)
app.include_router(rating.router, dependencies=[Depends(require_admin)])
app.include_router(admin.router, dependencies=[Depends(require_admin)])  # owner's evaluation tool


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "ClothesWear AI Stylist Backend"}
