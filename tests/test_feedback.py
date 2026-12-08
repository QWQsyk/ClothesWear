"""Feedback learning, favourites-only saving, target date / fast mode, wardrobe diagnosis."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import backend.routers.stylist as stylist_router
from backend.database import Base, get_db
from backend.main import app
from backend.models import AISettings, CalendarLog, Garment, Outfit, OutfitFeedback, UserProfile
from backend.services.preferences import compute_preferences, record_feedback
from backend.services.wardrobe_insights import diagnose


def G(i, name, cat, color, hx, lo, hi, **kw):
    return Garment(id=i, name=name, category=cat, sub_category=kw.get("sub", ""), primary_color=color,
                   primary_color_hex=hx, color_temp="中性", material=kw.get("mat", "棉"), fit_type="合身",
                   temp_min=lo, temp_max=hi, style_tags=[], occasions=["日常通勤"], seasons=kw.get("seasons", []),
                   original_image_path=f"/images/originals/x{i}.png", wear_count=kw.get("worn", 1))


WARDROBE = [
    G(1, "白T", "tops", "云朵纯白", "#F2F4F8", 12, 30),
    G(2, "灰卫衣", "tops", "高级中灰", "#80828A", 8, 22),
    G(3, "牛仔裤", "bottoms", "复古丹宁蓝", "#526A8E", 5, 25),
    G(4, "卡其裤", "bottoms", "经典卡其", "#C5B095", 5, 25),
    G(5, "白板鞋", "shoes", "云朵纯白", "#F2F4F8", 0, 30),
    G(6, "乐福鞋", "shoes", "曜石黑", "#1C1C1E", 0, 30),
]


@pytest.fixture
def env(monkeypatch):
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
    for g in WARDROBE:
        db.add(Garment(**{c.name: getattr(g, c.name) for c in Garment.__table__.columns}))
    db.add(UserProfile())
    db.add(AISettings(openai_api_key=""))  # no LLM in tests
    db.commit()
    db.close()

    seen_dates = []

    async def fake_weather(lat, lon, city_display="上海", target_date=None):
        seen_dates.append(target_date)
        return {"city": city_display, "date": target_date or "2026-11-24", "temp_min": 14, "temp_max": 22,
                "weather_desc": "晴", "rain_prob": 0, "source": "test"}

    monkeypatch.setattr(stylist_router, "get_weather_for_date", fake_weather)
    yield TestClient(app), Session, seen_dates
    app.dependency_overrides.clear()


def test_generated_outfits_are_not_saved_until_liked(env):
    c, S, _ = env
    outfits = c.post("/api/stylist/generate", json={"occasion": "日常通勤", "mode": "fast"}).json()["outfits"]
    assert outfits and all(not o["is_saved"] for o in outfits)
    oid = outfits[0]["id"]
    liked = c.post(f"/api/stylist/outfits/{oid}/feedback", json={"signal": "like"}).json()
    assert liked["is_saved"] and liked["user_feedback"] == "like"
    cleared = c.post(f"/api/stylist/outfits/{oid}/feedback", json={"signal": "clear"}).json()
    assert not cleared["is_saved"] and cleared["user_feedback"] is None


def test_replace_ids_removes_superseded_unsaved_outfits(env):
    c, S, _ = env
    fast = c.post("/api/stylist/generate", json={"mode": "fast"}).json()["outfits"]
    keep = fast[0]["id"]
    c.post(f"/api/stylist/outfits/{keep}/feedback", json={"signal": "like"})
    c.post("/api/stylist/generate", json={"mode": "full", "replace_ids": [o["id"] for o in fast]})
    db = S()
    ids = {o.id for o in db.query(Outfit).all()}
    db.close()
    assert keep in ids  # liked outfits survive
    assert not ({o["id"] for o in fast[1:]} & ids)


def test_old_unsaved_outfits_are_pruned_but_calendar_ones_kept(env):
    c, S, _ = env
    db = S()
    old = datetime.utcnow() - timedelta(days=5)
    db.add(Outfit(id=100, title="old", garment_ids=[1, 3], is_saved=False, created_at=old))
    db.add(Outfit(id=101, title="old-in-calendar", garment_ids=[1, 3], is_saved=False, created_at=old))
    db.add(CalendarLog(wear_date="2026-11-01", outfit_id=101))
    db.commit()
    db.close()
    c.post("/api/stylist/generate", json={"mode": "fast"})
    db = S()
    ids = {o.id for o in db.query(Outfit).all()}
    db.close()
    assert 100 not in ids and 101 in ids


def test_target_date_is_passed_to_weather(env):
    c, _, seen = env
    r = c.post("/api/stylist/generate", json={"mode": "fast", "target_date": "2026-11-28"}).json()
    assert seen[-1] == "2026-11-28"
    assert r["outfits"][0]["weather_snapshot"]["date"] == "2026-11-28"


def test_dislike_steers_next_generation(env):
    c, S, _ = env
    first = c.post("/api/stylist/generate", json={"mode": "fast"}).json()["outfits"][0]
    for _ in range(2):
        c.post(f"/api/stylist/outfits/{first['id']}/feedback", json={"signal": "dislike"})
    db = S()
    record_feedback(db, "dislike", first["garment_ids"], None)  # a second, older thumbs-down
    db.commit()
    db.close()
    nxt = c.post("/api/stylist/generate", json={"mode": "fast"}).json()["outfits"][0]
    assert set(nxt["garment_ids"]) != set(first["garment_ids"])


def test_preferences_weight_and_pairs(env):
    _, S, _ = env
    db = S()
    record_feedback(db, "lock", [1, 3, 5])
    record_feedback(db, "swap_out", [6])
    db.commit()
    prefs = compute_preferences(db)
    db.close()
    assert prefs["item"][1] > 0 and prefs["item"][6] < 0
    assert prefs["pair"][(1, 3)] > 0
    assert "白T" in prefs["liked_names"]


def test_dislike_reasons_route_to_the_right_scores(env):
    _, S, _ = env
    db = S()
    record_feedback(db, "dislike", [1, 3, 5], reason="item", detail={"garment_ids": [3]})
    record_feedback(db, "dislike", [2, 4, 6], reason="colors")
    record_feedback(db, "dislike", [1, 4, 6], reason="occasion", detail={"occasion": "重要会议"})
    db.commit()
    prefs = compute_preferences(db, include_ratings=False)
    plain = compute_preferences(db, include_ratings=False, use_reasons=False)
    db.close()
    # one piece: only that piece is blamed, no pairs
    assert prefs["item"].get(3, 0) < 0 and 1 not in prefs["item"] and 5 not in prefs["item"]
    assert (1, 3) not in prefs["pair"]
    # colours: the pairs, not the pieces
    assert prefs["pair"][(2, 4)] < 0 and 2 not in prefs["item"]
    # occasion: only for that occasion
    assert prefs["occasion_item"][("重要会议", 6)] < 0 and 6 not in prefs["item"]
    # without reasons every dislike blames everything, as before
    assert plain["item"][1] < 0 and plain["pair"][(1, 3)] < 0 and not plain["occasion_item"]


def test_too_cold_calibrates_temperature_not_clothes(env):
    _, S, _ = env
    db = S()
    for _ in range(2):
        record_feedback(db, "dislike", [2, 3, 5], reason="too_cold")
    db.commit()
    prefs = compute_preferences(db, include_ratings=False)
    record_feedback(db, "dislike", [2, 3, 5], reason="too_hot")
    db.commit()
    after_hot = compute_preferences(db, include_ratings=False)
    db.close()
    assert prefs["temp_offset"] > 1.5 and not prefs["item"] and not prefs["pair"]
    assert 0 < after_hot["temp_offset"] < prefs["temp_offset"]
    from backend.models import UserProfile
    from backend.services.ai_engine import _weather_targets
    w = {"temp_min": 14, "temp_max": 22}
    assert _weather_targets(w, UserProfile(), prefs)["outer"] < 14
    # learned offset stacks with the manual 怕冷/怕热 setting
    assert (_weather_targets(w, UserProfile(thermal_bias=-1), prefs)["outer"]
            == _weather_targets(w, UserProfile(), prefs)["outer"] - 1)


def test_dislike_reason_api(env):
    c, S, _ = env
    o = c.post("/api/stylist/generate", json={"mode": "fast"}).json()["outfits"][0]
    url = f"/api/stylist/outfits/{o['id']}/feedback"
    assert c.post(url, json={"signal": "dislike", "reason": "bogus"}).status_code == 400
    assert c.post(url, json={"signal": "dislike", "reason": "item", "garment_ids": [999]}).status_code == 400
    r = c.post(url, json={"signal": "dislike", "reason": "item", "garment_ids": [o["garment_ids"][0]]})
    assert r.status_code == 200 and r.json()["user_feedback"] == "dislike"
    r = c.post(url, json={"signal": "dislike", "reason": "occasion"})
    db = S()
    rows = db.query(OutfitFeedback).filter(OutfitFeedback.outfit_id == o["id"]).all()
    db.close()
    assert len(rows) == 1 and rows[0].reason == "occasion" and rows[0].detail["occasion"]


def test_diagnosis_flags_gaps_and_duplicates():
    wardrobe = [G(i, f"灰卫衣{i}", "tops", "高级中灰", "#80828A", 8, 22, sub="卫衣", worn=0) for i in range(1, 9)]
    wardrobe += [G(20, "牛仔裤", "bottoms", "复古丹宁蓝", "#526A8E", 5, 25), G(30, "板鞋", "shoes", "云朵纯白", "#F2F4F8", 0, 30)]
    titles = " ".join(d["title"] for d in diagnose(wardrobe))
    assert "下装偏少" in titles and "鞋履太少" in titles and "没有外套" in titles
    assert "撞款" in titles and "从没穿过" in titles
