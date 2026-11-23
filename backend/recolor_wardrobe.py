"""
Re-run colour extraction on every garment already in the wardrobe.

Only colour fields are touched (primary/secondary colour, hex, colour temp);
names, categories and other tags are left as-is.

Usage (from project root):
    ./.venv/bin/python -m backend.recolor_wardrobe          # dry run, prints diff
    ./.venv/bin/python -m backend.recolor_wardrobe --apply  # write to DB
"""
from __future__ import annotations

import sys

from PIL import Image

from .database import BASE_DIR, SessionLocal
from .models import Garment
from .services.image_proc import extract_garment_colors


def main(apply: bool) -> None:
    db = SessionLocal()
    changed = 0
    try:
        for g in db.query(Garment).order_by(Garment.id).all():
            rel = (g.cutout_image_path or g.original_image_path or "").lstrip("/")
            path = BASE_DIR / "data" / rel
            if not rel or not path.exists():
                print(f"[skip] #{g.id} {g.name}: image not found ({rel})")
                continue
            c = extract_garment_colors(Image.open(path))
            old = (g.primary_color, g.secondary_color, g.color_temp)
            new = (c["primary_color"], c["secondary_color"], c["color_temp"])
            if old != new or g.primary_color_hex != c["primary_color_hex"]:
                changed += 1
                print(f"#{g.id} {g.name}: {old} -> {new}")
                if apply:
                    g.primary_color = c["primary_color"]
                    g.primary_color_hex = c["primary_color_hex"]
                    g.secondary_color = c["secondary_color"]
                    g.secondary_color_hex = c["secondary_color_hex"]
                    g.color_temp = c["color_temp"]
        if apply:
            db.commit()
        print(f"{changed} garment(s) {'updated' if apply else 'would change (dry run)'}")
    finally:
        db.close()


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
