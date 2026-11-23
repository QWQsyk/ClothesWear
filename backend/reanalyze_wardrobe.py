"""
Re-tag every garment with the configured vision model (sub-category, material,
fit, temperature range, style tags, occasions, description). Colours come from
pixel extraction. Category and name are kept unless you pass the flags below.

Usage (from project root):
    ./.venv/bin/python -m backend.reanalyze_wardrobe                 # dry run
    ./.venv/bin/python -m backend.reanalyze_wardrobe --apply
    ./.venv/bin/python -m backend.reanalyze_wardrobe --apply --rename --recategorize
    ./.venv/bin/python -m backend.reanalyze_wardrobe --apply --ids=12,16   # only some items
"""
from __future__ import annotations

import asyncio
import sys

from PIL import Image

from .database import BASE_DIR, SessionLocal
from .models import AISettings, Garment
from .services.ai_engine import analyze_garment_with_ai
from .services.image_proc import extract_garment_colors

FIELDS = [
    "sub_category", "material", "fit_type", "seasons", "temp_min", "temp_max",
    "style_tags", "occasions", "ai_description",
    "primary_color", "primary_color_hex", "secondary_color", "secondary_color_hex", "color_temp",
]


async def main(apply: bool, rename: bool, recategorize: bool, ids: list) -> None:
    db = SessionLocal()
    settings = db.query(AISettings).first() or AISettings()
    try:
        query = db.query(Garment).order_by(Garment.id)
        if ids:
            query = query.filter(Garment.id.in_(ids))
        for g in query.all():
            orig = BASE_DIR / "data" / (g.original_image_path or "").lstrip("/")
            cut = BASE_DIR / "data" / (g.cutout_image_path or g.original_image_path or "").lstrip("/")
            if not orig.exists() or not cut.exists():
                print(f"[skip] #{g.id} {g.name}: image missing")
                continue
            colors = extract_garment_colors(Image.open(cut))
            # Send the cutout: the model sees only this garment, not a whole outfit photo
            res = await analyze_garment_with_ai(cut.read_bytes(), cut.name, colors, settings)
            if res.get("ai_source") == "local_smart_extractor":
                print(f"[skip] #{g.id} {g.name}: vision model unavailable")
                continue
            fields = list(FIELDS)
            if rename:
                fields.append("name")
            if recategorize:
                fields.append("category")
            elif res.get("category") != g.category:
                print(f"  note #{g.id}: model thinks category is {res.get('category')} (kept {g.category})")
            print(f"#{g.id} {g.name}")
            for f in fields:
                new = res.get(f)
                if new is None or new == "":
                    continue
                old = getattr(g, f)
                if old != new:
                    print(f"    {f}: {old!r} -> {new!r}")
                    if apply:
                        setattr(g, f, new)
        if apply:
            db.commit()
            print("applied")
        else:
            print("dry run — re-run with --apply to save")
    finally:
        db.close()


if __name__ == "__main__":
    id_arg = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--ids=")), "")
    ids = [int(x) for x in id_arg.split(",") if x.strip()]
    asyncio.run(main("--apply" in sys.argv, "--rename" in sys.argv, "--recategorize" in sys.argv, ids))
