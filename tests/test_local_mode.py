"""CW_LOCAL_MODE: personal single-user install, no login, only reachable from this machine."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import backend.auth as auth
from backend.auth import require_user, seed_keys_from_env, ensure_local_user, system_scope, user_scope
from backend.database import Base, get_db
from backend.main import app
from backend.models import AISettings, Garment, TryOnSettings, User


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setenv("CW_LOCAL_MODE", "1")
    monkeypatch.setattr(auth, "_local_user_id", None)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    S = sessionmaker(bind=engine)

    def override():
        db = S()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    import backend.services.image_access as ia
    monkeypatch.setattr(ia, "SessionLocal", S)
    app.dependency_overrides.pop(require_user, None)  # the real check, not the test bypass
    with system_scope():  # data created before the first request
        db = S()
        db.add(Garment(name="旧白T", category="tops", original_image_path="/images/x.png", primary_color="云朵纯白"))
        db.add(AISettings(openai_api_key=""))
        db.commit()
        db.close()
    yield S
    app.dependency_overrides.pop(get_db, None)


def test_no_login_needed_and_existing_data_is_claimed(local):
    c = TestClient(app)
    me = c.get("/api/auth/me").json()
    assert me["local_mode"] is True and me["user"]["is_admin"] is True and me["user"]["username"] == "local"
    assert [g["name"] for g in c.get("/api/wardrobe").json()] == ["旧白T"]
    assert c.get("/api/auth/status").json()["local_mode"] is True


def test_other_machines_are_refused(local):
    c = TestClient(app, client=("192.168.1.20", 50000))
    assert c.get("/api/auth/me").status_code == 403
    assert c.get("/api/wardrobe").status_code == 403


def test_register_is_disabled(local):
    r = TestClient(app).post("/api/auth/register", json={"username": "someone", "password": "password123"})
    assert r.status_code == 400


def test_local_user_can_reuse_existing_account(local, monkeypatch):
    db = local()
    db.add(User(username="syk", password_hash="x", is_admin=True))
    db.commit()
    monkeypatch.setenv("CW_LOCAL_USER", "syk")
    assert ensure_local_user(db).username == "syk"
    assert db.query(User).count() == 1
    db.close()


def test_env_keys_fill_empty_slots_only(local, monkeypatch):
    monkeypatch.setenv("CW_AI_API_KEY", "sk-from-env-0000000001")
    monkeypatch.setenv("CW_AI_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("CW_TRYON_API_KEY", "tryon-env-key-0001")
    db = local()
    user = ensure_local_user(db)
    seed_keys_from_env(db, user)
    with user_scope(user.id):
        ai = db.query(AISettings).one()
        assert ai.openai_api_key == "sk-from-env-0000000001"
        assert ai.openai_base_url == "https://api.deepseek.com/v1"
        assert db.query(TryOnSettings).one().api_key == "tryon-env-key-0001"
        ai.openai_api_key = "sk-typed-in-settings-page"
        db.commit()
    seed_keys_from_env(db, user)  # next start: a key saved in the UI is kept
    with user_scope(user.id):
        assert db.query(AISettings).one().openai_api_key == "sk-typed-in-settings-page"
    db.close()


def test_multi_user_mode_unchanged(local, monkeypatch):
    monkeypatch.setenv("CW_LOCAL_MODE", "0")
    c = TestClient(app)
    assert c.get("/api/wardrobe").status_code == 401
    assert c.get("/api/auth/status").json()["local_mode"] is False
