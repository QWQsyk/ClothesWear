"""Accounts: login, per-user data isolation, platform-key quotas, outbound URL whitelist."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import backend.services.tryon as vto
from backend.auth import require_user, system_scope, user_scope, verify_password, hash_password
from backend.database import Base, get_db
from backend.main import app
from backend.models import AISettings, Garment, Outfit, TryOnSettings, User


def _g(name, **kw):
    return Garment(name=name, category=kw.pop("category", "tops"), original_image_path="/images/x.png",
                   primary_color="云朵纯白", **kw)


@pytest.fixture
def real_auth(monkeypatch):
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
    app.dependency_overrides.pop(require_user, None)  # the real login check, not the test bypass
    with system_scope():  # data from before accounts existed
        db = S()
        db.add_all([_g("旧白T"), _g("旧牛仔裤", category="bottoms")])
        db.add(AISettings(openai_api_key=""))
        db.commit()
        db.close()
    yield S
    app.dependency_overrides.pop(get_db, None)


def _client(username, password="password123", register=True):
    c = TestClient(app)
    r = c.post(f"/api/auth/{'register' if register else 'login'}", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return c, r.json()


def test_password_hashing():
    h = hash_password("secret-pass")
    assert verify_password("secret-pass", h) and not verify_password("wrong", h) and "secret" not in h


def test_requires_login(real_auth):
    c = TestClient(app)
    assert c.get("/api/wardrobe").status_code == 401
    assert c.get("/api/auth/status").json()["has_users"] is False
    assert c.get("/api/health").status_code == 200


def test_first_user_is_admin_and_owns_old_data(real_auth):
    owner, data = _client("owner")
    assert data["user"]["is_admin"] and data["claimed_existing_data"]
    assert {g["name"] for g in owner.get("/api/wardrobe").json()} == {"旧白T", "旧牛仔裤"}

    friend, data = _client("friend")
    assert not data["user"]["is_admin"]
    assert friend.get("/api/wardrobe").json() == []  # starts empty, can't see the owner's wardrobe

    # logging in again works; wrong password doesn't
    again, _ = _client("friend", register=False)
    assert again.get("/api/auth/me").json()["user"]["username"] == "friend"
    assert TestClient(app).post("/api/auth/login", json={"username": "friend", "password": "nope-nope"}).status_code == 401
    assert TestClient(app).post("/api/auth/register", json={"username": "friend", "password": "password123"}).status_code == 409


def test_users_cannot_touch_each_others_rows(real_auth):
    S = real_auth
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    db = S()
    with system_scope():
        owner_g = db.query(Garment).filter(Garment.name == "旧白T").one()
        owner_id = db.query(User).filter(User.username == "owner").one().id
        db.add(Outfit(id=500, title="owner look", garment_ids=[owner_g.id], user_id=owner_id))
        db.commit()
        gid = owner_g.id
    db.close()

    assert friend.put(f"/api/wardrobe/{gid}", json={"name": "改掉"}).status_code == 404
    assert friend.delete(f"/api/wardrobe/{gid}").status_code in (404, 400)
    assert friend.post("/api/stylist/outfits/500/feedback", json={"signal": "like"}).status_code == 404
    assert all(o["id"] != 500 for o in friend.get("/api/stylist/outfits").json())
    assert friend.post("/api/calendar", json={"wear_date": "2026-12-01", "outfit_id": 500}).status_code == 404
    assert owner.get(f"/api/wardrobe").json()[0]["name"] in {"旧白T", "旧牛仔裤"}  # untouched

    # rows created through the API are stamped with the creator
    with user_scope(owner_id):
        db = S()
        db.add(_g("新衬衫"))
        db.commit()
        assert db.query(Garment).filter(Garment.name == "新衬衫").one().user_id == owner_id
        db.close()


def test_calendar_same_day_for_two_users(real_auth):
    S = real_auth
    a, _ = _client("owner")
    b, _ = _client("friend")
    db = S()
    with system_scope():
        ids = {u.username: u.id for u in db.query(User)}
        ga = db.query(Garment).first()
        gb = _g("朋友的T", user_id=ids["friend"])
        db.add(gb)
        db.flush()
        db.add_all([Outfit(id=601, title="a", garment_ids=[ga.id], user_id=ids["owner"]),
                    Outfit(id=602, title="b", garment_ids=[gb.id], user_id=ids["friend"])])
        db.commit()
    db.close()
    assert a.post("/api/calendar", json={"wear_date": "2026-12-02", "outfit_id": 601}).status_code == 200
    assert b.post("/api/calendar", json={"wear_date": "2026-12-02", "outfit_id": 602}).status_code == 200
    logs_a = a.get("/api/calendar").json()["logs"]
    assert [l["outfit_id"] for l in logs_a] == [601]


def test_non_admin_limited_to_known_providers(real_auth):
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    bad = {"openai_base_url": "http://127.0.0.1:8000/v1", "openai_api_key": "k"}
    assert friend.put("/api/settings/ai", json=bad).status_code == 400
    assert friend.put("/api/settings/ai", json={"active_provider": "local_ollama"}).status_code == 400
    assert friend.put("/api/tryon/settings", json={"base_url": "http://169.254.169.254/"}).status_code == 400
    assert friend.post("/api/keys", json={"api_key": "sk-x", "base_url": "http://10.0.0.5/v1"}).status_code == 400
    assert friend.get("/api/settings/ollama/models").status_code == 403
    ok = {"openai_base_url": "https://api.deepseek.com", "openai_api_key": "sk-mine"}
    assert friend.put("/api/settings/ai", json=ok).status_code == 200
    assert owner.put("/api/settings/ai", json=bad).status_code == 200  # the admin may use anything


def test_platform_key_with_daily_quota(real_auth, monkeypatch):
    S = real_auth
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    owner.put("/api/tryon/settings", json={"provider": "ark", "api_key": "ark-platform-key"})
    db = S()
    with system_scope():
        fid = db.query(User).filter(User.username == "friend").one().id
        g = _g("朋友的T", user_id=fid)
        db.add(g)
        db.flush()
        db.add(Outfit(id=700, title="f", garment_ids=[g.id], user_id=fid))
        db.add(Outfit(id=701, title="f2", garment_ids=[g.id], user_id=fid))
        db.add(TryOnSettings(user_id=fid, model_image_path="/images/photos/friend.png"))
        db.commit()
    db.close()

    monkeypatch.setattr(vto, "tryon_ready", lambda cfg: bool(cfg and cfg.api_key and cfg.model_image_path))
    s = friend.get("/api/tryon/settings").json()["settings"]
    assert s["uses_platform"] and s["ready"] and s["api_key"] == ""  # never shows the site's key

    monkeypatch.setenv("CW_DAILY_TRYON_LIMIT", "1")
    monkeypatch.setattr(vto, "tryon_ready", lambda cfg: bool(cfg and cfg.api_key and cfg.model_image_path))
    used = []
    monkeypatch.setattr(vto, "start_job", lambda kind, coro: (coro.close(), used.append(kind), "job-x")[2])
    assert friend.post("/api/tryon/outfits/700").status_code == 200
    r = friend.post("/api/tryon/outfits/701")
    assert r.status_code == 429 and "额度" in r.json()["detail"]
    assert friend.get("/api/auth/me").json()["quota"]["tryon"] == {"used": 1, "limit": 1}
    assert owner.post("/api/tryon/outfits/700").status_code == 404  # still the friend's outfit


def test_jobs_are_private():
    vto.JOBS["j1"] = {"id": "j1", "kind": "tryon", "status": "done", "created": 0, "result": {}, "error": "", "owner": 7}
    try:
        assert vto.job_status("j1", owner=7) is not None
        assert vto.job_status("j1", owner=8) is None
    finally:
        vto.JOBS.pop("j1", None)


@pytest.fixture
def image_dir(tmp_path, monkeypatch):
    import backend.services.image_access as ia
    for sub in ("originals", "cutouts", "photos", "_trash"):
        (tmp_path / sub).mkdir()
        (tmp_path / sub / "a.png").write_bytes(b"\x89PNG fake")
    (tmp_path / "originals" / "fresh.png").write_bytes(b"\x89PNG fresh")
    monkeypatch.setattr(ia, "IMAGES_DIR", tmp_path)
    return tmp_path


def test_images_are_private(real_auth, image_dir):
    S = real_auth
    assert TestClient(app).get("/images/originals/a.png").status_code == 401  # not logged in
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    db = S()
    with system_scope():
        db.query(Garment).filter(Garment.name == "旧白T").update({"original_image_path": "/images/originals/a.png"})
        db.commit()
    db.close()

    r = owner.get("/images/originals/a.png")
    assert r.status_code == 200 and r.content == b"\x89PNG fake" and "private" in r.headers["cache-control"]
    assert friend.get("/images/originals/a.png").status_code == 404  # someone else's photo
    assert owner.get("/images/_trash/a.png").status_code == 404
    assert owner.get("/images/../wardrobe.db").status_code == 404
    assert owner.get("/images/originals/missing.png").status_code == 404

    # a file written during the friend's request belongs to them even before any row points at it
    from backend.services.image_access import own_image
    fid = S().query(User).filter(User.username == "friend").one().id
    own_image("/images/originals/fresh.png", user_id=fid)
    assert friend.get("/images/originals/fresh.png").status_code == 200
    assert owner.get("/images/originals/fresh.png").status_code == 404


def test_login_brute_force_is_throttled(real_auth, monkeypatch):
    from backend.services import ratelimit
    monkeypatch.setitem(ratelimit.LIMITS, "login_fail_user", (3, 900))
    _client("owner")
    c = TestClient(app)
    for _ in range(3):
        assert c.post("/api/auth/login", json={"username": "owner", "password": "wrong-pass"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "owner", "password": "password123"})
    assert r.status_code == 429 and "分钟" in r.json()["detail"]  # locked even with the right password
    ratelimit.reset_all()
    assert c.post("/api/auth/login", json={"username": "owner", "password": "password123"}).status_code == 200


def test_registration_throttled_per_ip(real_auth, monkeypatch):
    from backend.services import ratelimit
    monkeypatch.setitem(ratelimit.LIMITS, "register_ip", (2, 3600))
    _client("u1")
    _client("u2")
    r = TestClient(app).post("/api/auth/register", json={"username": "u3", "password": "password123"})
    assert r.status_code == 429


def test_client_ip_ignores_forged_forwarded_for():
    from types import SimpleNamespace
    from backend.services.ratelimit import client_ip
    req = lambda peer, xff="": SimpleNamespace(client=SimpleNamespace(host=peer), headers={"x-forwarded-for": xff})
    assert client_ip(req("8.8.8.8", "1.1.1.1")) == "8.8.8.8"  # direct: header ignored
    assert client_ip(req("127.0.0.1", "1.1.1.1, 9.9.9.9, 127.0.0.1")) == "9.9.9.9"  # via proxies


def test_password_change_logs_out_other_browsers(real_auth):
    a, _ = _client("owner")
    b, _ = _client("owner", register=False)
    r = a.post("/api/auth/password", json={"old_password": "password123", "new_password": "newpassword1"})
    assert r.status_code == 200
    assert a.get("/api/auth/me").status_code == 200
    assert b.get("/api/auth/me").status_code == 401
    assert TestClient(app).post("/api/auth/login", json={"username": "owner", "password": "newpassword1"}).status_code == 200


def test_cannot_borrow_someone_elses_image_path(real_auth, image_dir):
    S = real_auth
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    db = S()
    with system_scope():
        db.query(Garment).filter(Garment.name == "旧白T").update({"original_image_path": "/images/originals/a.png"})
        db.commit()
    db.close()
    body = {"name": "偷来的", "category": "tops", "original_image_path": "/images/originals/a.png",
            "cutout_image_path": ""}
    assert friend.post("/api/wardrobe", json=body).status_code == 400
    assert friend.get("/images/originals/a.png").status_code == 404  # still hidden
    assert owner.post("/api/wardrobe", json=body).status_code == 200  # the owner may reuse their own


def test_upload_limits(real_auth, image_dir, monkeypatch):
    import io
    from PIL import Image
    import backend.services.uploads as up
    monkeypatch.setattr(up, "IMAGES_DIR", image_dir)
    _client("owner")
    friend, _ = _client("friend")

    buf = io.BytesIO()
    Image.new("RGB", (40, 40), (200, 10, 10)).save(buf, format="PNG")
    png = buf.getvalue()

    r = friend.post("/api/settings/profile/photo", files={"file": ("x.txt", b"not an image", "text/plain")})
    assert r.status_code == 400 and "无法识别" in r.json()["detail"]

    monkeypatch.setenv("CW_MAX_UPLOAD_MB", str(len(png) / 2 / 1024 / 1024))
    r = friend.post("/api/settings/profile/photo", files={"file": ("x.png", png, "image/png")})
    assert r.status_code == 413
    monkeypatch.delenv("CW_MAX_UPLOAD_MB")

    monkeypatch.setattr(up, "IMAGES_DIR", image_dir)
    import backend.routers.settings as st
    monkeypatch.setattr(st, "IMAGES_DIR", image_dir)
    r = friend.post("/api/settings/profile/photo", files={"file": ("x.png", png, "image/png")})
    assert r.status_code == 200, r.text
    url = r.json()["photo"]["url"]
    assert friend.get(url).status_code == 200  # their own upload is viewable right away

    monkeypatch.setenv("CW_MAX_STORAGE_MB", "0")
    r = friend.post("/api/settings/profile/photo", files={"file": ("x.png", png, "image/png")})
    assert r.status_code == 413 and "空间" in r.json()["detail"]


def test_thumbnails_follow_the_same_access_rule(real_auth, image_dir):
    import io
    from PIL import Image
    S = real_auth
    buf = io.BytesIO()
    Image.new("RGBA", (1200, 1600), (10, 20, 30, 128)).save(buf, "PNG")
    (image_dir / "cutouts" / "big.png").write_bytes(buf.getvalue())
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    db = S()
    with system_scope():
        db.query(Garment).filter(Garment.name == "旧白T").update({"cutout_image_path": "/images/cutouts/big.png"})
        db.commit()
    db.close()
    r = owner.get("/images/cutouts/big.png?thumb=1")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    im = Image.open(io.BytesIO(r.content))
    assert im.width == 500 and im.mode == "RGBA"  # resized, transparency kept
    assert len(r.content) < len(buf.getvalue())
    assert friend.get("/images/cutouts/big.png?thumb=1").status_code == 404
    assert owner.get("/images/_thumbs/cutouts/big.webp").status_code == 404  # cache not directly reachable


def test_thumbnail_widths(real_auth, image_dir):
    import io
    from PIL import Image
    S = real_auth
    buf = io.BytesIO()
    Image.new("RGB", (1600, 2000), (200, 100, 50)).save(buf, "PNG")
    (image_dir / "originals" / "photo.png").write_bytes(buf.getvalue())
    owner, _ = _client("owner")
    db = S()
    with system_scope():
        db.query(Garment).filter(Garment.name == "旧白T").update({"original_image_path": "/images/originals/photo.png"})
        db.commit()
    db.close()
    sizes = {w: Image.open(io.BytesIO(owner.get(f"/images/originals/photo.png?w={w}").content)).width
             for w in (200, 300, 800, 5000)}
    assert sizes == {200: 200, 300: 320, 800: 800, 5000: 1200}  # snapped to the allowed set, capped
    assert len(list((image_dir / "_thumbs").rglob("*.webp"))) == 4



def test_many_images_at_once_do_not_starve_the_api(tmp_path, image_dir, monkeypatch):
    """A phone loading a whole wardrobe used to hold one DB connection per image until the
    file was sent, exhausting the pool so the outfit API timed out."""
    import io
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image
    import backend.services.image_access as ia
    from backend import database

    # file-backed DB with the production pool settings (the in-memory fixture has one shared connection)
    engine = create_engine(f"sqlite:///{tmp_path / 'w.db'}", connect_args={"check_same_thread": False, "timeout": 15},
                           pool_size=10, max_overflow=20, pool_timeout=10)
    from sqlalchemy import event
    event.listen(engine, "connect", database._sqlite_pragmas)
    Base.metadata.create_all(engine)
    S = sessionmaker(bind=engine)

    def override():
        db = S()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    app.dependency_overrides.pop(require_user, None)
    monkeypatch.setattr(ia, "SessionLocal", S)
    try:
        owner, _ = _client("owner")
        db = S()
        with system_scope():
            oid = db.query(User).filter(User.username == "owner").one().id
            for i in range(40):
                buf = io.BytesIO()
                Image.new("RGB", (900, 1200), (i * 5, 80, 120)).save(buf, "PNG")
                (image_dir / "cutouts" / f"g{i}.png").write_bytes(buf.getvalue())
                db.add(_g(f"衣服{i}", cutout_image_path=f"/images/cutouts/g{i}.png", user_id=oid))
            db.commit()
        db.close()
        with ThreadPoolExecutor(max_workers=40) as ex:
            imgs = [ex.submit(owner.get, f"/images/cutouts/g{i}.png?w=500") for i in range(40)]
            api = ex.submit(owner.get, "/api/wardrobe")
            assert all(f.result(timeout=60).status_code == 200 for f in imgs)
            r = api.result(timeout=60)
            assert r.status_code == 200 and len(r.json()) == 40
    finally:
        app.dependency_overrides.pop(get_db, None)
