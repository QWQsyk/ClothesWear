"""Saved API keys: every key the user saves anywhere is remembered so they can switch back later."""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from ..models import AISettings, ApiKey, TryOnSettings

MASK = "••••"

# host fragment -> display name
_HOST_NAMES = [
    ("bigmodel.cn", "智谱 GLM"),
    ("deepseek.com", "DeepSeek"),
    ("googleapis.com", "Google Gemini"),
    ("volces.com", "火山方舟"),
    ("dashscope", "阿里云百炼"),
    ("siliconflow", "硅基流动"),
    ("openrouter.ai", "OpenRouter"),
    ("openai.com", "OpenAI"),
    ("anthropic.com", "Anthropic"),
]

SLOTS = ("vision", "text", "tryon")


def mask(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return MASK
    return f"{key[:3]}{MASK}{key[-4:]}"


def service_name(base_url: str) -> str:
    host = (urlparse(base_url or "").hostname or "").lower()
    for frag, name in _HOST_NAMES:
        if frag in host:
            return name
    return host or "自定义服务"


def find_key(db: Session, key: str) -> Optional[ApiKey]:
    """Saved row holding this exact key. Compared after decryption: stored values are encrypted with a
    random nonce, so SQL equality can't match them (see backend/services/secret_box.py)."""
    return next((r for r in db.query(ApiKey).all() if r.api_key == key), None)


def remember_key(db: Session, api_key: Optional[str], base_url: Optional[str]) -> Optional[ApiKey]:
    """Add a key to the saved list (deduplicated by the key itself). Masked/empty values are ignored."""
    key = (api_key or "").strip()
    if not key or MASK in key:
        return None
    row = find_key(db, key)
    if row:
        if base_url and not row.base_url:
            row.base_url = base_url.strip()
        row.last_used_at = datetime.utcnow()
        return row
    row = ApiKey(label=f"{service_name(base_url or '')} · {key[-4:]}", base_url=(base_url or "").strip(),
                 api_key=key, last_used_at=datetime.utcnow())
    db.add(row)
    return row


def current_slots(db: Session) -> Dict[str, str]:
    """Which key is in which slot right now: slot -> raw key."""
    ai = db.query(AISettings).first()
    vto = db.query(TryOnSettings).first()
    out: Dict[str, str] = {}
    if ai and (ai.openai_api_key or "").strip():
        out["vision"] = ai.openai_api_key.strip()
    if ai and (ai.text_base_url or "").strip():
        out["text"] = (ai.text_api_key or "").strip() or (ai.openai_api_key or "").strip()
    if vto and (vto.api_key or "").strip():
        out["tryon"] = vto.api_key.strip()
    return out


def sync_current(db: Session) -> None:
    """Keys in use must be in the list (e.g. saved before this feature existed). In-use keys can't be
    deleted, so this never brings back a key the user removed."""
    ai = db.query(AISettings).first()
    vto = db.query(TryOnSettings).first()
    changed = False
    if ai:
        changed |= _remember_quiet(db, ai.openai_api_key, ai.openai_base_url)
        changed |= _remember_quiet(db, ai.text_api_key, ai.text_base_url)
    if vto:
        changed |= _remember_quiet(db, vto.api_key, vto.base_url)
    if changed:
        db.commit()


def _remember_quiet(db: Session, key: Optional[str], base_url: Optional[str]) -> bool:
    key = (key or "").strip()
    if not key or find_key(db, key):
        return False
    remember_key(db, key, base_url)
    return True


def public(row: ApiKey, slots: Dict[str, str]) -> Dict:
    return {
        "id": row.id,
        "label": row.label or "",
        "base_url": row.base_url or "",
        "service": service_name(row.base_url or ""),
        "api_key": mask(row.api_key),
        "in_use": [s for s in SLOTS if slots.get(s) == row.api_key],
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
    }


def list_keys(db: Session) -> List[Dict]:
    sync_current(db)
    slots = current_slots(db)
    rows = db.query(ApiKey).order_by(ApiKey.last_used_at.desc().nullslast(), ApiKey.id.desc()).all()
    return [public(r, slots) for r in rows]
