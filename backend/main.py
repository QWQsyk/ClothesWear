from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .database import Base, IMAGES_DIR, SessionLocal, engine
from .routers import calendar, settings, stylist, wardrobe
from .seed_demo import ensure_default_records


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_default_records(db, force_reseed_demo=False)
    finally:
        db.close()
    yield


app = FastAPI(
    title="ClothesWear Editorial Wardrobe & AI Stylist API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/images", StaticFiles(directory=str(IMAGES_DIR)), name="images")

app.include_router(wardrobe.router)
app.include_router(stylist.router)
app.include_router(calendar.router)
app.include_router(settings.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "ClothesWear AI Stylist Backend"}
