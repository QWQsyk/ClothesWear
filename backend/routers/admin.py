"""Admin-only account management: list users, reset a forgotten password, disable an account."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import drop_user_sessions, hash_password, require_admin
from ..database import get_db
from ..models import AISettings, Garment, TryOnSettings, UsageEvent, User
from ..services.platform import daily_limit

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _per_user(db: Session, model, *filters) -> Dict[int, int]:
    q = db.query(model.user_id, func.count()).execution_options(skip_user_scope=True)
    for f in filters:
        q = q.filter(f)
    return dict(q.group_by(model.user_id).all())


def _with_own_key(db: Session) -> set:
    ids = set()
    for model, col in ((AISettings, AISettings.openai_api_key), (TryOnSettings, TryOnSettings.api_key)):
        for uid, key in db.query(model.user_id, col).execution_options(skip_user_scope=True):
            if (key or "").strip():
                ids.add(uid)
    return ids


@router.get("/users")
def list_users(db: Session = Depends(get_db)) -> Dict[str, Any]:
    since = datetime.utcnow() - timedelta(days=1)
    garments = _per_user(db, Garment)
    ai = _per_user(db, UsageEvent, UsageEvent.kind == "ai", UsageEvent.created_at >= since)
    tryon = _per_user(db, UsageEvent, UsageEvent.kind == "tryon", UsageEvent.created_at >= since)
    own_key = _with_own_key(db)
    users: List[Dict[str, Any]] = []
    for u in db.query(User).order_by(User.id):
        users.append({
            "id": u.id, "username": u.username, "is_admin": bool(u.is_admin),
            "is_active": u.is_active is not False, "must_change_password": bool(u.must_change_password),
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "garments": garments.get(u.id, 0), "own_key": u.id in own_key,
            "usage_today": {"ai": ai.get(u.id, 0), "tryon": tryon.get(u.id, 0)},
        })
    return {"users": users, "limits": {"ai": daily_limit("ai"), "tryon": daily_limit("tryon")}}


def _target(db: Session, user_id: int, admin: User) -> User:
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="没有这个用户")
    if u.id == admin.id:
        raise HTTPException(status_code=400, detail="不能对自己操作，改自己的密码请用「账号与安全」")
    return u


def temporary_password() -> str:
    # unambiguous characters, easy to read out to a friend
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Sets a one-time temporary password; the user must pick a new one after logging in."""
    u = _target(db, user_id, admin)
    temp = temporary_password()
    u.password_hash = hash_password(temp)
    u.must_change_password = True
    drop_user_sessions(db, u.id)
    db.commit()
    return {"username": u.username, "temporary_password": temp}


class ActiveIn(BaseModel):
    active: bool


@router.post("/users/{user_id}/active")
def set_active(user_id: int, body: ActiveIn, admin: User = Depends(require_admin),
               db: Session = Depends(get_db)) -> Dict[str, Any]:
    u = _target(db, user_id, admin)
    if u.is_admin and not body.active:
        raise HTTPException(status_code=400, detail="不能停用管理员账号")
    u.is_active = body.active
    if not body.active:
        drop_user_sessions(db, u.id)
    db.commit()
    return {"id": u.id, "is_active": u.is_active}
