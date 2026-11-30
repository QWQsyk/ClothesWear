import os
import sys
from pathlib import Path

# never create or read data/secret.key from tests
os.environ.setdefault("CW_SECRET_KEY", "test-only-secret")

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


@pytest.fixture(autouse=True)
def isolated_ratings(tmp_path, monkeypatch):
    """Never read or write the user's real rating set from tests."""
    import backend.services.rating_set as rs

    monkeypatch.setattr(rs, "STORE", tmp_path / "ratings.json")


@pytest.fixture(autouse=True)
def isolated_side_stores(monkeypatch):
    """Image-ownership records and rate-limit counters never touch the real DB / leak between tests."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import backend.services.image_access as ia
    from backend.database import Base
    from backend.services import ratelimit

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(ia, "SessionLocal", sessionmaker(bind=engine))
    ia._ALLOWED.clear()
    ratelimit.reset_all()
    yield
    ratelimit.reset_all()


@pytest.fixture(autouse=True)
def system_user_scope():
    """Existing tests predate accounts: run them as an all-seeing admin (see backend/auth.py)."""
    from types import SimpleNamespace

    from backend.auth import SYSTEM, require_user, set_scope
    from backend.main import app

    async def as_system():
        set_scope(SYSTEM)
        return SimpleNamespace(id=None, username="test", is_admin=True)

    token = set_scope(SYSTEM)
    app.dependency_overrides[require_user] = as_system
    yield
    app.dependency_overrides.pop(require_user, None)
    from backend.auth import _scope

    _scope.reset(token)
