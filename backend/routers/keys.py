from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import check_base_url, get_current_user
from ..database import get_db
from ..models import AISettings, ApiKey
from ..services import key_vault
from ..services import tryon as vto
from .settings import OPENAI_PROVIDER_PRESETS, _public_settings
from .tryon import _get_cfg as _get_tryon_cfg
from .tryon import _public as _public_tryon

router = APIRouter(prefix="/api/keys", tags=["keys"])

# default text model when the text slot moves to another service
_TEXT_DEFAULTS = {
    "deepseek.com": "deepseek-flash",
    "bigmodel.cn": "glm-4-flash",
    "siliconflow": "deepseek-ai/DeepSeek-V3",
}


class KeyIn(BaseModel):
    label: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None


class ApplyIn(BaseModel):
    slot: str  # vision | text | tryon


def _host(url: str) -> str:
    return (urlparse(url or "").hostname or "").lower()


def _row(db: Session, key_id: int) -> ApiKey:
    row = db.query(ApiKey).filter(ApiKey.id == key_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="找不到这个 Key")
    return row


@router.get("")
def list_keys(db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"keys": key_vault.list_keys(db)}


@router.post("")
def add_key(payload: KeyIn, request: Request, db: Session = Depends(get_db)) -> Dict[str, Any]:
    check_base_url(get_current_user(request), payload.base_url)
    key = (payload.api_key or "").strip()
    if not key or key_vault.MASK in key:
        raise HTTPException(status_code=400, detail="请填写完整的 API Key")
    if key_vault.find_key(db, key):
        raise HTTPException(status_code=400, detail="这个 Key 已经保存过了")
    row = key_vault.remember_key(db, key, payload.base_url)
    row.last_used_at = None  # added, not used yet
    if (payload.label or "").strip():
        row.label = payload.label.strip()[:100]
    db.commit()
    return {"keys": key_vault.list_keys(db)}


@router.patch("/{key_id}")
def edit_key(key_id: int, payload: KeyIn, request: Request, db: Session = Depends(get_db)) -> Dict[str, Any]:
    check_base_url(get_current_user(request), payload.base_url)
    row = _row(db, key_id)
    if payload.label is not None:
        row.label = payload.label.strip()[:100]
    if payload.base_url is not None:
        row.base_url = payload.base_url.strip()
    db.commit()
    return {"keys": key_vault.list_keys(db)}


@router.delete("/{key_id}")
def delete_key(key_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Removes it from the saved list. Keys that a slot is using can't be removed (switch first)."""
    row = _row(db, key_id)
    names = {"vision": "视觉打标", "text": "穿搭推理", "tryon": "AI 试穿"}
    used = [names[s] for s, k in key_vault.current_slots(db).items() if k == row.api_key]
    if used:
        raise HTTPException(status_code=400, detail=f"「{'、'.join(used)}」正在用这个 Key，先切换到别的 Key 再删除")
    db.delete(row)
    db.commit()
    return {"keys": key_vault.list_keys(db)}


@router.post("/{key_id}/apply")
def apply_key(key_id: int, req: ApplyIn, request: Request, db: Session = Depends(get_db)) -> Dict[str, Any]:
    row = _row(db, key_id)
    base = (row.base_url or "").strip().rstrip("/")
    check_base_url(get_current_user(request), base)
    notes = []

    if req.slot in ("vision", "text"):
        ai = db.query(AISettings).first()
        if not ai:
            ai = AISettings()
            db.add(ai)
        if req.slot == "vision":
            moved = bool(base) and _host(base) != _host(ai.openai_base_url or "")
            ai.active_provider = "cloud_openai"
            ai.openai_api_key = row.api_key
            if base:
                ai.openai_base_url = base
                preset = next((p for p in OPENAI_PROVIDER_PRESETS
                               if p["id"] != "custom" and _host(p["base_url"]) == _host(base)), None)
                ai.openai_preset = preset["id"] if preset else "custom"
                if moved and preset:
                    ai.openai_vision_model = preset["vision_model"]
                    if not (ai.text_base_url or "").strip():
                        ai.openai_text_model = preset["text_model"]
                elif moved:
                    notes.append("换了服务商，请确认视觉模型名是这家支持的")
        else:
            if not base:
                raise HTTPException(status_code=400, detail="这个 Key 没有填 Base URL，无法用作推理模型")
            moved = _host(base) != _host(ai.text_base_url or ai.openai_base_url or "")
            ai.text_base_url, ai.text_api_key = base, row.api_key
            if moved:
                default = next((m for frag, m in _TEXT_DEFAULTS.items() if frag in _host(base)), None)
                if default:
                    ai.openai_text_model = default
                else:
                    notes.append("换了服务商，请确认推理模型名是这家支持的")
    elif req.slot == "tryon":
        cfg = _get_tryon_cfg(db)
        cfg.api_key = row.api_key
        preset = next((p for p in vto.PRESETS if _host(p["base_url"]) == _host(base)), None) if base else None
        if preset and preset["id"] != cfg.provider:
            cfg.provider, cfg.base_url, cfg.model = preset["id"], preset["base_url"], preset["model"]
        elif base:
            cfg.base_url = base
        if base and not preset:
            notes.append("这个 Key 的服务不在试穿支持列表里，可能用不了")
        cfg.updated_at = datetime.utcnow()
    else:
        raise HTTPException(status_code=400, detail="slot 只能是 vision、text 或 tryon")

    row.last_used_at = datetime.utcnow()
    db.commit()
    ai = db.query(AISettings).first()
    return {
        "keys": key_vault.list_keys(db),
        "ai_settings": _public_settings(ai) if ai else None,
        "tryon_settings": _public_tryon(_get_tryon_cfg(db)),
        "notes": notes,
    }
