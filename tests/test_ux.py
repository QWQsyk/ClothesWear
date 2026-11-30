"""UX round: stale try-on clearing, discard, batch try-on, taste notes, tag review, buy suggestions, migration."""
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

import backend.routers.stylist as stylist_router
import backend.services.tryon as vto
from backend.migrations import ensure_columns
from backend.models import CalendarLog, Garment, Outfit, OutfitFeedback, TryOnSettings
from backend.services.garment_review import review_reasons
from backend.services.wardrobe_insights import diagnose
from tests.test_feedback import G, env  # noqa: F401  (fixture)


def test_refine_swap_clears_tryon_image(env, monkeypatch):
    c, S, _ = env
    db = S()
    db.add(Outfit(id=50, title="A", garment_ids=[1, 3, 5], tryon_image_path="/images/tryons/vto_abc.png"))
    db.add(Outfit(id=51, title="B", garment_ids=[1, 3, 5], tryon_image_path="/images/tryons/vto_abc.png"))
    db.commit()
    db.close()

    async def fake_refine(outfit, instruction, all_garments, profile, settings):
        ids = [2, 3, 5] if "换" in instruction else list(outfit.garment_ids)
        return {"garment_ids": ids, "canvas_layout": [], "color_palette": [], "styling_reason": "",
                "styling_tips": "", "reply": "ok"}

    monkeypatch.setattr(stylist_router, "refine_outfit_conversational", fake_refine)
    r = c.post("/api/stylist/outfits/50/refine", json={"instruction": "换件上衣"}).json()
    assert r["tryon_cleared"] is True and r["tryon_image_path"] == ""
    r = c.post("/api/stylist/outfits/51/refine", json={"instruction": "文案再短一点"}).json()
    assert r["tryon_cleared"] is False and r["tryon_image_path"].endswith("vto_abc.png")


def test_discard_only_drops_unsaved_unscheduled(env):
    c, S, _ = env
    db = S()
    db.add_all([Outfit(id=60, title="x", garment_ids=[1], is_saved=False), Outfit(id=61, title="y", garment_ids=[1], is_saved=True),
                Outfit(id=62, title="z", garment_ids=[1], is_saved=False)])
    db.add(CalendarLog(wear_date="2026-11-26", outfit_id=62))
    db.commit()
    db.close()
    c.post("/api/stylist/outfits/discard", json={"ids": [60, 61, 62]})
    db = S()
    assert {o.id for o in db.query(Outfit)} == {61, 62}
    db.close()


def test_taste_note_mentions_liked_items(env):
    c, S, _ = env
    db = S()
    db.add(Outfit(id=70, title="liked", garment_ids=[1, 3, 5]))
    db.add(Outfit(id=71, title="new", garment_ids=[1, 3, 6], is_saved=True))
    db.commit()
    db.close()
    c.post("/api/stylist/outfits/70/feedback", json={"signal": "like"})
    outs = {o["id"]: o for o in c.get("/api/stylist/outfits").json()}
    assert outs[70]["taste_note"] == ""  # the liked look itself doesn't echo
    assert "根据你的反馈" in outs[71]["taste_note"] and "白T" in outs[71]["taste_note"]


def test_batch_tryon_skips_looks_already_tried(env, monkeypatch):
    c, S, _ = env
    db = S()
    db.add(TryOnSettings(api_key="k", model_image_path="/images/photos/m.png"))
    db.add(Outfit(id=80, title="done", garment_ids=[1, 3], tryon_image_path="/images/tryons/vto_x.png"))
    db.add(Outfit(id=81, title="todo", garment_ids=[2, 4]))
    db.commit()
    db.close()
    monkeypatch.setattr(vto, "tryon_ready", lambda cfg: True)
    started = []
    monkeypatch.setattr(vto, "start_job", lambda kind, coro: (coro.close(), started.append(kind), "job1")[2])
    r = c.post("/api/tryon/batch", json={"outfit_ids": [80, 81]}).json()
    assert r == {"jobs": {"81": "job1"}, "skipped": [80]}


def test_batch_tryon_requires_setup(env):
    c, _, _ = env
    assert c.post("/api/tryon/batch", json={"outfit_ids": [1]}).status_code == 400


def test_review_reasons():
    ok = G(1, "白色衬衫", "tops", "云朵纯白", "#fff", 10, 26, seasons=["春"])
    assert review_reasons(ok) == []
    wrong_cat = G(2, "豆绿短款羽绒服", "tops", "鼠尾草绿", "#9EAD98", -5, 10, seasons=["冬"])
    assert any("羽绒" in r for r in review_reasons(wrong_cat))
    wrong_color = G(3, "棕色豹纹阔腿裤", "bottoms", "曜石黑", "#1C1C1E", 5, 25, seasons=["秋"])
    assert any("颜色" in r for r in review_reasons(wrong_color))
    dress = G(4, "驼色吊带裙", "one_piece", "驼色", "#B28E68", 18, 30, seasons=["夏"])
    assert review_reasons(dress) == []
    narrow = G(5, "背心", "tops", "云朵纯白", "#fff", 20, 22, seasons=["夏"])
    assert any("温度" in r for r in review_reasons(narrow))
    wrong_color.tags_confirmed = True
    assert review_reasons(wrong_color) == []


def test_diagnosis_gives_buy_suggestions():
    tops = [G(i, f"上衣{i}", "tops", c, "#fff", 10, 26) for i, c in
            enumerate(["云朵纯白", "高级中灰", "复古丹宁蓝", "云朵纯白", "鼠尾草绿", "燕麦米白"], 1)]
    items = tops + [G(20, "白裤", "bottoms", "云朵纯白", "#fff", 5, 25), G(21, "板鞋", "shoes", "云朵纯白", "#fff", 0, 30)]
    diag = {d["title"]: d for d in diagnose(items)}
    assert "下装偏少" in diag and "优先买" in diag["下装偏少"]["suggestion"]
    assert "白色" not in diag["下装偏少"]["suggestion"].split("的")[0]  # already owns a white pair
    assert "靴" in diag["鞋履太少"]["suggestion"]
    assert "suggestion" in diag["没有外套"]


def test_ensure_columns_adds_missing_column(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE garments (id INTEGER PRIMARY KEY, name TEXT)"))
    ensure_columns(eng)
    ensure_columns(eng)  # idempotent
    assert "tags_confirmed" in {c["name"] for c in inspect(eng).get_columns("garments")}
