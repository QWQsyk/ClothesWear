"""
Platform keys + daily quotas.

A user who hasn't configured their own key borrows the admin's ("platform") settings for
paid calls, limited per day. Users with their own key, and admins, are unlimited.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..auth import current_user_id
from ..models import AISettings, TryOnSettings, UsageEvent, User

_COPY_AI = [c.name for c in AISettings.__table__.columns if c.name not in ("id", "user_id", "cooldown_days")]
_COPY_TRYON = ["provider", "base_url", "api_key", "model"]


def daily_limit(kind: str) -> int:
    defaults = {"ai": 30, "tryon": 5}
    return int(os.getenv(f"CW_DAILY_{kind.upper()}_LIMIT", defaults[kind]))


def _admin_row(db: Session, model):
    admin = db.query(User).filter(User.is_admin == True).order_by(User.id).first()  # noqa: E712
    if not admin:
        return None
    return (db.query(model).execution_options(skip_user_scope=True)
            .filter(model.user_id == admin.id).first())


def _is_admin(db: Session) -> bool:
    uid = current_user_id()
    if uid is None:
        return True  # scripts / tests
    u = db.query(User).filter(User.id == uid).first()
    return bool(u and u.is_admin)


def used_today(db: Session, kind: str) -> int:
    since = datetime.utcnow() - timedelta(days=1)
    return db.query(UsageEvent).filter(UsageEvent.kind == kind, UsageEvent.created_at >= since).count()


def quota_status(db: Session) -> dict:
    return {k: {"used": used_today(db, k), "limit": daily_limit(k)} for k in ("ai", "tryon")}


def charge(db: Session, kind: str) -> None:
    """Count one platform-paid call; 429 when today's quota is used up (rolling 24h)."""
    limit = daily_limit(kind)
    if used_today(db, kind) >= limit:
        what = "AI 试穿" if kind == "tryon" else "AI 推荐/识别"
        raise HTTPException(status_code=429,
                            detail=f"今天的{what}免费额度（{limit} 次）已用完。可以明天再来，或在「审美档案与 AI 设置」里填自己的 API Key，不限次数。")
    db.add(UsageEvent(kind=kind))
    db.commit()


def _ai_has_key(s: Optional[AISettings]) -> bool:
    return bool(s and (s.active_provider == "local_ollama" or (s.openai_api_key or "").strip()))


def effective_ai_settings(db: Session, charge_kind: Optional[str] = "ai") -> Tuple[AISettings, bool]:
    """(settings to use, is_platform). Charges the quota when the platform's key is borrowed."""
    own = db.query(AISettings).first()
    if _ai_has_key(own) or _is_admin(db):
        return own or AISettings(), False
    platform = _admin_row(db, AISettings)
    if not _ai_has_key(platform) or platform.active_provider == "local_ollama":
        return own or AISettings(), False  # nothing to borrow: rule engine fallback
    if charge_kind:
        charge(db, charge_kind)
    s = AISettings(**{k: getattr(platform, k) for k in _COPY_AI})
    s.cooldown_days = own.cooldown_days if own else 3
    return s, True


def platform_ai_available(db: Session) -> bool:
    own = db.query(AISettings).first()
    return _ai_has_key(own) or (not _is_admin(db) and _ai_has_key(_admin_row(db, AISettings)))


def effective_tryon_settings(db: Session, own: TryOnSettings) -> Tuple[TryOnSettings, bool]:
    """User's own try-on config, or the admin's provider/key with the user's own model photo."""
    if (own.api_key or "").strip() or _is_admin(db):
        return own, False
    platform = _admin_row(db, TryOnSettings)
    if not platform or not (platform.api_key or "").strip():
        return own, False
    cfg = TryOnSettings(**{k: getattr(platform, k) for k in _COPY_TRYON},
                        model_image_path=own.model_image_path, model_source=own.model_source)
    return cfg, True
