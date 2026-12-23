"""Server-hardening checks: oversized images, rate-limit memory, poster paths, request validation."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import app
from backend.services import ratelimit
from tests.test_auth import _client, real_auth  # noqa: F401  (fixture)


def _png(size):
    buf = io.BytesIO()
    Image.new("1", size).save(buf, format="PNG")  # 1-bit: a huge canvas compresses to a few KB
    return buf.getvalue()


def test_huge_pixel_count_is_rejected(real_auth):  # noqa: F811
    friend, _ = _client("owner")
    # 70M pixels: above our 60M limit but below Pillow's own hard error (2x), where it only warns
    r = friend.post("/api/settings/profile/photo", files={"file": ("x.png", _png((7000, 10000)), "image/png")})
    assert r.status_code == 413 and "像素" in r.json()["detail"]


def test_rate_limit_lookups_do_not_grow_the_table():
    for i in range(500):
        ratelimit.check("login_fail_user", f"nobody-{i}")
    assert not ratelimit._hits  # looking a key up must not store it


def test_rate_limit_forgets_expired_keys(monkeypatch):
    monkeypatch.setattr(ratelimit, "_SWEEP_EVERY", 10)
    monkeypatch.setattr(ratelimit, "_next_sweep", 10)
    t = [1000.0]
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: t[0])
    for i in range(9):
        ratelimit.hit("login_fail_user", f"old-{i}")
    t[0] += 16 * 60  # past the 15-minute window
    ratelimit.hit("login_fail_user", "new")
    assert list(ratelimit._hits) == [("login_fail_user", "new")]


def test_overlong_credentials_are_refused(real_auth):  # noqa: F811
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": "x" * 5000, "password": "password123"})
    assert r.status_code == 422
    assert not ratelimit._hits  # nothing stored for it


def test_unknown_user_login_still_hashes(real_auth, monkeypatch):  # noqa: F811
    import backend.routers.auth as ra
    calls = []
    real = ra.verify_password
    monkeypatch.setattr(ra, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    r = TestClient(app).post("/api/auth/login", json={"username": "ghost", "password": "password123"})
    assert r.status_code == 401 and len(calls) == 1  # same work as for a real account


def test_canvas_cannot_point_at_someone_elses_image(real_auth):  # noqa: F811
    from backend.auth import user_scope
    from backend.models import Outfit, User
    S = real_auth
    _client("owner")
    friend, me = _client("friend")
    db = S()
    with user_scope(me["user"]["id"]):
        o = Outfit(title="t", garment_ids=[], canvas_layout=[], user_id=me["user"]["id"])
        db.add(o)
        db.commit()
        oid = o.id
    db.close()
    bad = {"canvas_layout": [{"image_url": "/images/photos/body_someone.png", "x": 1, "y": 1}]}
    assert friend.put(f"/api/stylist/outfits/{oid}/canvas", json=bad).status_code == 400
    traversal = {"canvas_layout": [{"image_url": "/../../etc/passwd"}]}
    assert friend.put(f"/api/stylist/outfits/{oid}/canvas", json=traversal).status_code == 400
    assert friend.put(f"/api/stylist/outfits/{oid}/canvas", json={"canvas_layout": [{"x": 1}]}).status_code == 200


def test_poster_ignores_paths_outside_images(tmp_path, monkeypatch):
    import backend.services.ai_engine as ae
    out = tmp_path / "poster.png"
    layout = [{"image_url": "/../../etc/passwd", "z_index": "front"}, {"image_url": "/images/../wardrobe.db"}]
    ae._render_tryon_poster(out, [{"url": "/images/../../secret"}], layout, [])  # must not raise
    assert out.exists()


def test_stylist_target_date_must_be_a_date():
    r = TestClient(app).post("/api/stylist/generate", json={"target_date": "not-a-date"})
    assert r.status_code == 422
