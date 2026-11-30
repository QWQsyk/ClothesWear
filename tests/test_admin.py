"""Admin account management and the command-line password reset."""
import pytest
from fastapi.testclient import TestClient

from backend.auth import system_scope
from backend.main import app
from backend.models import User
from tests.test_auth import _client, real_auth  # noqa: F401  (fixture)


def _ids(S):
    db = S()
    with system_scope():
        out = {u.username: u.id for u in db.query(User)}
    db.close()
    return out


def test_only_admin_can_manage(real_auth):
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    assert friend.get("/api/admin/users").status_code == 403
    users = owner.get("/api/admin/users").json()["users"]
    assert [u["username"] for u in users] == ["owner", "friend"]
    assert users[0]["garments"] == 2 and users[1]["garments"] == 0  # owner claimed the old wardrobe


def test_reset_password_forces_change(real_auth):
    S = real_auth
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    fid = _ids(S)["friend"]
    r = owner.post(f"/api/admin/users/{fid}/reset-password")
    temp = r.json()["temporary_password"]
    assert r.status_code == 200 and len(temp) == 14
    assert friend.get("/api/auth/me").status_code == 401  # old login ended
    assert TestClient(app).post("/api/auth/login", json={"username": "friend", "password": "password123"}).status_code == 401

    c, data = _client("friend", password=temp, register=False)
    assert data["user"]["must_change_password"] is True
    assert c.post("/api/auth/password", json={"old_password": temp, "new_password": "brand-new-pass"}).status_code == 200
    assert c.get("/api/auth/me").json()["user"]["must_change_password"] is False
    assert owner.post(f"/api/admin/users/{_ids(S)['owner']}/reset-password").status_code == 400  # not on yourself


def test_disable_account(real_auth):
    S = real_auth
    owner, _ = _client("owner")
    friend, _ = _client("friend")
    fid = _ids(S)["friend"]
    assert owner.post(f"/api/admin/users/{fid}/active", json={"active": False}).status_code == 200
    assert friend.get("/api/wardrobe").status_code == 401
    r = TestClient(app).post("/api/auth/login", json={"username": "friend", "password": "password123"})
    assert r.status_code == 403 and "停用" in r.json()["detail"]
    assert owner.post(f"/api/admin/users/{fid}/active", json={"active": True}).status_code == 200
    _client("friend", register=False)


def test_cli_reset(real_auth, monkeypatch, capsys):
    import backend.reset_password as rp
    S = real_auth
    _client("owner")
    monkeypatch.setattr(rp, "SessionLocal", S)
    monkeypatch.setattr(rp, "ensure_columns", lambda e: None)
    monkeypatch.setattr(rp.Base.metadata, "create_all", lambda bind: None)

    assert rp.main(["--list"]) == 0 and "owner" in capsys.readouterr().out
    assert rp.main(["nobody"]) == 1
    assert rp.main(["owner", "--temp"]) == 0
    temp = capsys.readouterr().out.split("：")[1].split("（")[0]
    _client("owner", password=temp, register=False)

    answers = iter(["typed-password", "typed-password"])
    monkeypatch.setattr(rp.getpass, "getpass", lambda prompt="": next(answers))
    assert rp.main(["owner"]) == 0
    _, data = _client("owner", password="typed-password", register=False)
    assert data["user"]["must_change_password"] is False
