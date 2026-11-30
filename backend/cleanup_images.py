"""
Find image files that nothing references any more (uploads that were analysed
but never saved, deleted garments, re-uploads) and move them to a trash folder.

Referenced = used by a garment (original / cutout), an outfit (try-on image,
canvas layout), the profile's body photos, or the saved try-on model photo. Files changed in the last
24 hours are kept, since they may belong to an upload that is still being
reviewed. Demo seed images (demo_*) are always kept.

Usage (from project root):
    ./.venv/bin/python -m backend.cleanup_images            # dry run: list what would move
    ./.venv/bin/python -m backend.cleanup_images --apply    # move to data/images/_trash/<timestamp>/

Nothing is deleted; empty the _trash folder yourself once you're happy.
"""
from __future__ import annotations

import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Set

from .database import IMAGES_DIR, SessionLocal
from .models import Garment, Outfit, TryOnSettings, UserProfile

SUBDIRS = ("originals", "cutouts", "tryons", "photos")
GRACE_SECONDS = 24 * 3600


def referenced_files() -> Set[str]:
    refs: Set[str] = set()

    def add(url) -> None:
        if isinstance(url, str) and url.startswith("/images/"):
            refs.add(url[len("/images/"):])

    db = SessionLocal()
    try:
        for g in db.query(Garment).all():
            add(g.original_image_path)
            add(g.cutout_image_path)
        for o in db.query(Outfit).all():
            add(o.tryon_image_path)
            for item in o.canvas_layout or []:
                add(item.get("image_url"))
        for p in db.query(UserProfile).all():
            for photo in p.body_photos or []:
                add(photo.get("url"))
        for t in db.query(TryOnSettings).all():
            add(t.model_image_path)
    finally:
        db.close()
    return refs


def find_orphans() -> list:
    refs = referenced_files()
    now = time.time()
    orphans = []
    for sub in SUBDIRS:
        folder = IMAGES_DIR / sub
        if not folder.exists():
            continue
        for f in folder.iterdir():
            if not f.is_file() or f.name.startswith("."):
                continue
            rel = f"{sub}/{f.name}"
            if rel in refs or f.name.startswith("demo_"):
                continue
            if now - f.stat().st_mtime < GRACE_SECONDS:
                continue
            orphans.append(f)
    return orphans


def main(apply: bool) -> None:
    orphans = find_orphans()
    total = sum(f.stat().st_size for f in orphans)
    by_sub = {}
    for f in orphans:
        by_sub[f.parent.name] = by_sub.get(f.parent.name, 0) + 1
    print(f"{len(orphans)} unreferenced file(s), {total / 1e6:.1f} MB: {by_sub}")
    if not apply:
        for f in orphans[:20]:
            print("  ", f.relative_to(IMAGES_DIR))
        if len(orphans) > 20:
            print(f"   ... and {len(orphans) - 20} more")
        print("dry run — re-run with --apply to move them to data/images/_trash/")
        return
    trash = IMAGES_DIR / "_trash" / datetime.now().strftime("%Y%m%d-%H%M%S")
    for f in orphans:
        dest = trash / f.parent.name / f.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(dest))
    print(f"moved to {trash}")


if __name__ == "__main__":
    try:
        from backend.auth import system_scope
    except ImportError:  # run as a module: python -m backend.xxx
        from .auth import system_scope
    with system_scope():  # images referenced by any account count
        main("--apply" in sys.argv)
