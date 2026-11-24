"""API behaviour on an isolated in-memory database."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.models import AISettings, Garment, Outfit


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    db = Session()
    for i in (1, 2, 3):
        db.add(Garment(id=i, name=f"g{i}", category="tops", original_image_path="/images/x.png", wear_count=0))
    db.add(Outfit(id=1, title="A", garment_ids=[1, 2]))
    db.add(Outfit(id=2, title="B", garment_ids=[2, 3]))
    db.add(AISettings(openai_api_key="sk-abcdefghijklmnop1234"))
    db.commit()
    # no `with` block: startup hooks (demo seeding on the real DB) don't run
    yield TestClient(app), Session
    app.dependency_overrides.clear()


def counts(Session):
    db = Session()
    try:
        return {g.id: g.wear_count for g in db.query(Garment).order_by(Garment.id)}
    finally:
        db.close()


def test_calendar_counts_do_not_double(client):
    c, S = client
    c.post("/api/calendar", json={"wear_date": "2026-11-24", "outfit_id": 1})
    assert counts(S) == {1: 1, 2: 1, 3: 0}
    c.post("/api/calendar", json={"wear_date": "2026-11-24", "outfit_id": 1})  # re-save same
    assert counts(S) == {1: 1, 2: 1, 3: 0}
    c.post("/api/calendar", json={"wear_date": "2026-11-24", "outfit_id": 2})  # swap outfit
    assert counts(S) == {1: 0, 2: 1, 3: 1}
    c.delete("/api/calendar/2026-11-24")
    assert counts(S) == {1: 0, 2: 0, 3: 0}


def test_last_worn_date_follows_remaining_logs(client):
    c, S = client
    c.post("/api/calendar", json={"wear_date": "2026-11-20", "outfit_id": 1})
    c.post("/api/calendar", json={"wear_date": "2026-11-24", "outfit_id": 1})
    c.delete("/api/calendar/2026-11-24")
    db = S()
    assert db.get(Garment, 1).last_worn_date == "2026-11-20"
    assert db.get(Garment, 1).wear_count == 1
    db.close()


def test_api_key_is_masked_and_preserved(client):
    c, S = client
    s = c.get("/api/settings/ai").json()["settings"]
    assert s["openai_api_key"] == "sk-••••1234"
    r = c.put("/api/settings/ai", json=s).json()  # form sends masked value back
    assert r["openai_api_key"] == "sk-••••1234"
    db = S()
    assert db.query(AISettings).first().openai_api_key == "sk-abcdefghijklmnop1234"
    db.close()
    s["openai_api_key"] = "sk-newkey000000009999"
    c.put("/api/settings/ai", json=s)
    db = S()
    assert db.query(AISettings).first().openai_api_key == "sk-newkey000000009999"
    db.close()


@pytest.mark.parametrize("path", ["../../backend/main.py", "/images/originals/../../wardrobe.db", "/etc/passwd"])
def test_segment_rejects_paths_outside_originals(client, path):
    c, _ = client
    r = c.post("/api/wardrobe/segment/preview", json={"original_image_path": path, "points": [{"x": 0.5, "y": 0.5}]})
    assert r.status_code in (400, 503)
