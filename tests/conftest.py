import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODELS = ROOT / "data" / "models"
# reference photos live outside data/images so image cleanup never touches them
FIXTURES = ROOT / "data" / "test_fixtures"


@pytest.fixture
def scratch_images(tmp_path, monkeypatch):
    """Redirect image output of the segmentation pipeline into a temp dir."""
    import backend.services.image_proc as ip

    for sub in ("originals", "cutouts", "tryons"):
        (tmp_path / sub).mkdir()
    monkeypatch.setattr(ip, "IMAGES_DIR", tmp_path)
    return tmp_path
