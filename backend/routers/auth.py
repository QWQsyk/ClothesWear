from __future__ import annotations

import os
import re
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import (COOKIE, SESSION_DAYS, cookie_secure, create_session, drop_session, hash_password,
                    drop_user_sessions, local_mode, require_user, system_scope, user_from_token, verify_password)
from ..database import get_db
from ..migrations import claim_unowned_rows
from ..models import User
from ..services import ratelimit
from ..services.platform import quota_status

router = APIRouter(prefix="/api/auth", tags=["auth"])

_USERNAME = re.compile(r"^[A-Za-z0-9_\-一-鿿]{2,32}$")


class Credentials(BaseModel):
    # caps keep a bogus multi-MB "username" from being stored as a rate-limit key
    username: str = Field(max_length=64)
    password: str = Field(max_length=1024)
    invite_code: str = Field("", max_length=256)


_DUMMY_HASH: str = ""


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if not _DUMMY_HASH:
        _DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")
    return _DUMMY_HASH


def _public(user: User) -> Dict[str, Any]:
    return {"id": user.id, "username": user.username, "is_admin": bool(user.is_admin),
            "must_change_password": bool(user.must_change_password)}


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                    secure=cookie_secure(), path="/")


def _not_in_local_mode() -> None:
    if local_mode():
        raise HTTPException(status_code=400, detail="本地模式不需要注册或登录")


@router.get("/status")
def auth_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Public: lets the login screen say whether this is first-run setup and if an invite is needed."""
    has_users = db.query(User).first() is not None
    return {
        "has_users": has_users,
        "registration_open": os.getenv("CW_ALLOW_REGISTRATION", "1") == "1" or not has_users,
        "invite_required": bool(os.getenv("CW_INVITE_CODE")) and has_users,
        "local_mode": local_mode(),
    }


@router.post("/register")
def register(body: Credentials, request: Request, response: Response,
             db: Session = Depends(get_db)) -> Dict[str, Any]:
    _not_in_local_mode()
    ip = ratelimit.client_ip(request)
    ratelimit.check("register_ip", ip)
    username = body.username.strip()
    first = db.query(User).first() is None
    if not first:
        if os.getenv("CW_ALLOW_REGISTRATION", "1") != "1":
            raise HTTPException(status_code=403, detail="暂未开放注册")
        code = os.getenv("CW_INVITE_CODE", "")
        if code and body.invite_code.strip() != code:
            raise HTTPException(status_code=403, detail="邀请码不正确")
    if not _USERNAME.match(username):
        raise HTTPException(status_code=400, detail="用户名需 2–32 位，可用中文、字母、数字、下划线和短横线")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="密码至少 8 位")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="这个用户名已被注册")

    ratelimit.hit("register_ip", ip)  # only successful sign-ups count
    user = User(username=username, password_hash=hash_password(body.password), is_admin=first)
    db.add(user)
    db.commit()
    db.refresh(user)
    if first:
        # the very first account is the owner: it takes over everything created before accounts existed
        with system_scope():
            claim_unowned_rows(db, user.id)
    _set_cookie(response, create_session(db, user))
    return {"user": _public(user), "claimed_existing_data": first}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response,
          db: Session = Depends(get_db)) -> Dict[str, Any]:
    username = body.username.strip()
    ip = ratelimit.client_ip(request)
    name_key = username.lower()
    # checked before the password: a locked account doesn't reveal whether a guess was right
    ratelimit.check("login_fail_ip", ip)
    ratelimit.check("login_fail_user", name_key)
    user = db.query(User).filter(User.username == username).first()
    if not user:
        # same slow hash as a real check, so response time doesn't reveal which usernames exist
        verify_password(body.password, _dummy_hash())
    if not user or not verify_password(body.password, user.password_hash):
        ratelimit.hit("login_fail_ip", ip)
        ratelimit.hit("login_fail_user", name_key)
        raise HTTPException(status_code=401, detail="用户名或密码不正确")
    ratelimit.clear("login_fail_user", name_key)
    if user.is_active is False:
        raise HTTPException(status_code=403, detail="这个账号已被管理员停用")
    _set_cookie(response, create_session(db, user))
    return {"user": _public(user)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> Dict[str, Any]:
    drop_session(db, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(require_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"user": _public(user), "quota": None if user.is_admin else quota_status(db),
            "local_mode": local_mode()}


class PasswordChange(BaseModel):
    old_password: str
    new_password: str


@router.post("/password")
def change_password(body: PasswordChange, request: Request, user: User = Depends(require_user),
                    db: Session = Depends(get_db)) -> Dict[str, Any]:
    key = f"id:{user.id}"
    ratelimit.check("login_fail_user", key)
    u = db.query(User).filter(User.id == user.id).first()
    if not verify_password(body.old_password, u.password_hash):
        ratelimit.hit("login_fail_user", key)
        raise HTTPException(status_code=400, detail="原密码不正确")
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="新密码至少 8 位")
    if body.new_password == body.old_password:
        raise HTTPException(status_code=400, detail="新密码不能和原密码一样")
    u.password_hash = hash_password(body.new_password)
    u.must_change_password = False
    # log out every other browser that had this account open; keep the current one
    drop_user_sessions(db, u.id, keep_token=request.cookies.get(COOKIE))
    db.commit()
    return {"ok": True}
