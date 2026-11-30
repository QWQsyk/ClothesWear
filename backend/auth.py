"""
Accounts, login sessions and per-user data scoping.

Every table with a ``user_id`` column is filtered to the logged-in user automatically,
at the SQLAlchemy session level, so routers and services keep writing plain
``db.query(Garment)`` and still only ever see the caller's rows.

Fail-closed: the scope defaults to "nobody" (matches no rows). A request only sees data
after ``require_user`` has set the scope. Scripts and app startup that need to see
everything wrap their work in ``system_scope()``.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from typing import Iterator, Optional, Union
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request
from sqlalchemy import event
from sqlalchemy.orm import Session, with_loader_criteria

from .database import get_db
from .models import (AISettings, ApiKey, AuthSession, CalendarLog, Garment, Outfit, OutfitFeedback,
                     TryOnSettings, UsageEvent, User, UserProfile)

SCOPED_MODELS = (Garment, Outfit, CalendarLog, OutfitFeedback, UserProfile, AISettings, ApiKey,
                 TryOnSettings, UsageEvent)

COOKIE = "cw_session"
SESSION_DAYS = 30


class _Sentinel:
    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return self.name


NOBODY = _Sentinel("NOBODY")  # default: sees nothing
SYSTEM = _Sentinel("SYSTEM")  # startup / scripts / tests: sees everything, writes stay unowned

_scope: ContextVar[Union[int, _Sentinel]] = ContextVar("cw_user_scope", default=NOBODY)


def current_scope() -> Union[int, _Sentinel]:
    return _scope.get()


def current_user_id() -> Optional[int]:
    v = _scope.get()
    return v if isinstance(v, int) else None


def set_scope(value: Union[int, _Sentinel]):
    return _scope.set(value)


@contextmanager
def system_scope() -> Iterator[None]:
    token = _scope.set(SYSTEM)
    try:
        yield
    finally:
        _scope.reset(token)


@contextmanager
def user_scope(user_id: int) -> Iterator[None]:
    token = _scope.set(user_id)
    try:
        yield
    finally:
        _scope.reset(token)


@event.listens_for(Session, "do_orm_execute")
def _scope_queries(state) -> None:
    if state.is_column_load or state.is_relationship_load:
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get("skip_user_scope"):
        return
    scope = _scope.get()
    if scope is SYSTEM:
        return
    uid = scope if isinstance(scope, int) else -1  # NOBODY matches no rows
    for model in SCOPED_MODELS:
        state.statement = state.statement.options(
            with_loader_criteria(model, model.user_id == uid, include_aliases=True)
        )


@event.listens_for(Session, "before_flush")
def _stamp_owner(session, flush_context, instances) -> None:
    uid = current_user_id()
    if uid is None:
        return
    for obj in session.new:
        if isinstance(obj, SCOPED_MODELS) and getattr(obj, "user_id", None) is None:
            obj.user_id = uid


# ---------------------------------------------------------------- passwords & sessions

_PBKDF2_ROUNDS = 600_000  # OWASP 2023 guidance for PBKDF2-HMAC-SHA256


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=_token_hash(token), user_id=user.id,
                       expires_at=datetime.utcnow() + timedelta(days=SESSION_DAYS)))
    db.commit()
    return token


def drop_session(db: Session, token: Optional[str]) -> None:
    if token:
        db.query(AuthSession).filter(AuthSession.token_hash == _token_hash(token)).delete()
        db.commit()


def user_from_token(db: Session, token: Optional[str]) -> Optional[User]:
    if not token:
        return None
    s = db.query(AuthSession).filter(AuthSession.token_hash == _token_hash(token)).first()
    if not s or s.expires_at < datetime.utcnow():
        return None
    user = db.query(User).filter(User.id == s.user_id).first()
    if user is None or user.is_active is False:  # disabled accounts are logged out everywhere
        return None
    return user


def drop_user_sessions(db: Session, user_id: int, keep_token: Optional[str] = None) -> None:
    q = db.query(AuthSession).filter(AuthSession.user_id == user_id)
    if keep_token:
        q = q.filter(AuthSession.token_hash != _token_hash(keep_token))
    q.delete()


def cookie_secure() -> bool:
    return os.getenv("CW_COOKIE_SECURE", "0") == "1"


# ---------------------------------------------------------------- FastAPI dependencies

# ---------------------------------------------------------------- local single-user mode

_LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}


def local_mode() -> bool:
    """``CW_LOCAL_MODE=1``: personal install on one computer. No sign-up or login: every request
    from this machine acts as one built-in owner account. Requests from other machines are refused."""
    return os.getenv("CW_LOCAL_MODE", "0") == "1"


def ensure_local_user(db: Session) -> User:
    """The built-in owner account of local mode (created on first use, takes over pre-existing data)."""
    from .migrations import claim_unowned_rows

    # CW_LOCAL_USER: reuse an existing account (e.g. after switching from the multi-user setup)
    name = os.getenv("CW_LOCAL_USER", "").strip() or "local"
    user = db.query(User).filter(User.username == name).first()
    if user is None:
        first = db.query(User).first() is None
        # unusable random password: local mode never asks for it
        user = User(username=name, password_hash=hash_password(secrets.token_urlsafe(32)), is_admin=True)
        db.add(user)
        db.commit()
        db.refresh(user)
        if first:
            token = _scope.set(SYSTEM)
            try:
                claim_unowned_rows(db, user.id)
            finally:
                _scope.reset(token)
    elif not user.is_admin or user.is_active is False:
        user.is_admin, user.is_active = True, True
        db.commit()
    return user


def seed_keys_from_env(db: Session, user: User) -> None:
    """Fill empty API key slots of the local account from ``.env`` (``CW_AI_API_KEY`` etc.).
    Keys already saved in the settings page win; the env is only a starting point."""
    env = lambda k: os.getenv(k, "").strip()  # noqa: E731
    if not (env("CW_AI_API_KEY") or env("CW_TRYON_API_KEY")):
        return
    token = _scope.set(user.id)
    try:
        ai = db.query(AISettings).first()
        if env("CW_AI_API_KEY") and (ai is None or not (ai.openai_api_key or "").strip()):
            if ai is None:
                ai = AISettings()
                db.add(ai)
            ai.active_provider = "cloud_openai"
            ai.openai_api_key = env("CW_AI_API_KEY")
            if env("CW_AI_BASE_URL"):
                ai.openai_base_url = env("CW_AI_BASE_URL")
                ai.openai_preset = "custom"
            if env("CW_AI_VISION_MODEL"):
                ai.openai_vision_model = env("CW_AI_VISION_MODEL")
            if env("CW_AI_TEXT_MODEL"):
                ai.openai_text_model = env("CW_AI_TEXT_MODEL")
        vto = db.query(TryOnSettings).first()
        if env("CW_TRYON_API_KEY") and (vto is None or not (vto.api_key or "").strip()):
            if vto is None:
                vto = TryOnSettings()
                db.add(vto)
            vto.api_key = env("CW_TRYON_API_KEY")
            for col, var in (("provider", "CW_TRYON_PROVIDER"), ("base_url", "CW_TRYON_BASE_URL"),
                             ("model", "CW_TRYON_MODEL")):
                if env(var):
                    setattr(vto, col, env(var))
        db.commit()
    finally:
        _scope.reset(token)


_local_user_id: Optional[int] = None


def _local_user(request: Request, db: Session) -> User:
    global _local_user_id
    host = (request.client.host if request.client else "") or ""
    if host not in _LOOPBACK:
        raise HTTPException(status_code=403, detail="本地模式只允许在本机访问")
    user = db.query(User).filter(User.id == _local_user_id).first() if _local_user_id else None
    if user is None:
        user = ensure_local_user(db)
        _local_user_id = user.id
    return user


async def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Async on purpose: a context variable set here is visible to the endpoint that follows."""
    user = _local_user(request, db) if local_mode() else user_from_token(db, request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    set_scope(user.id)
    request.state.user = user
    return user


async def require_admin(user: User = Depends(require_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="只有管理员可以使用这个功能")
    return user


def get_current_user(request: Request) -> Optional[User]:
    return getattr(request.state, "user", None)


# ---------------------------------------------------------------- outbound URL whitelist

_ALLOWED_HOSTS = {
    "api.siliconflow.cn", "dashscope.aliyuncs.com", "openrouter.ai", "api.openai.com",
    "open.bigmodel.cn", "api.deepseek.com", "ark.cn-beijing.volces.com",
    "generativelanguage.googleapis.com", "api.moonshot.cn",
}


def allowed_hosts() -> set:
    extra = {h.strip().lower() for h in os.getenv("CW_EXTRA_ALLOWED_HOSTS", "").split(",") if h.strip()}
    return _ALLOWED_HOSTS | extra


def check_base_url(user: Optional[User], url: Optional[str]) -> None:
    """Non-admins may only point the server at known AI providers (no internal addresses)."""
    if not url or (user is not None and user.is_admin) or user is None:
        return
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in allowed_hosts():
        raise HTTPException(status_code=400,
                            detail=f"出于安全考虑，只能使用支持列表里的 AI 服务（{host or url} 不在列表中）")


@contextmanager
def script_scope() -> Iterator[None]:
    """
    For command-line import scripts: read and write as one account. ``CW_SCRIPT_USER=<username>``
    picks it, default the admin. Before any account exists, rows stay unowned and the first
    account to register claims them.
    """
    from .database import SessionLocal

    name = os.getenv("CW_SCRIPT_USER", "").strip()
    db = SessionLocal()
    try:
        q = db.query(User)
        user = (q.filter(User.username == name) if name else q.filter(User.is_admin == True).order_by(User.id)).first()  # noqa: E712
        if name and not user:
            raise SystemExit(f"CW_SCRIPT_USER={name}: no such account")
        uid = user.id if user else None
    finally:
        db.close()
    token = _scope.set(uid if uid is not None else SYSTEM)
    try:
        yield
    finally:
        _scope.reset(token)
