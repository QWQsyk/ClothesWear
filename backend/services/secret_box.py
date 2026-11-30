"""
Encryption at rest for API keys.

Columns declared as ``EncryptedString`` are stored as ``enc:v1:<Fernet token>`` (AES-128-CBC +
HMAC-SHA256) and decrypted transparently when loaded, so the rest of the code sees plain keys.

The secret comes from ``CW_SECRET_KEY`` (any long random string). Without it, one is generated
once into ``data/secret.key`` (mode 600). That protects a leaked database file or DB backup on its
own, but not a copy of the whole data folder: on a real server set ``CW_SECRET_KEY`` outside it.
Losing the secret means saved keys can't be decrypted (they read as empty and must be re-entered).
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import String, text
from sqlalchemy.types import TypeDecorator

from ..database import DATA_DIR

PREFIX = "enc:v1:"
KEY_FILE = DATA_DIR / "secret.key"
log = logging.getLogger(__name__)


def _load_secret() -> bytes:
    env = os.getenv("CW_SECRET_KEY", "").strip()
    if env:
        return env.encode()
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes().strip()
    secret = base64.urlsafe_b64encode(os.urandom(32))
    fd = os.open(str(KEY_FILE), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(secret)
    return secret


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    # any secret string -> a valid 32-byte Fernet key
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(_load_secret()).digest()))


def encrypt(value: str) -> str:
    if not value or value.startswith(PREFIX):
        return value
    return PREFIX + _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    if not value or not value.startswith(PREFIX):
        return value  # empty, or plaintext from before encryption (migrated at startup)
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken:
        log.warning("A stored API key can't be decrypted (CW_SECRET_KEY changed?); treating it as empty")
        return ""


class EncryptedString(TypeDecorator):
    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt(value) if isinstance(value, str) else value

    def process_result_value(self, value, dialect):
        return decrypt(value) if isinstance(value, str) else value


# table -> encrypted columns
ENCRYPTED_COLUMNS = {
    "ai_settings": ("openai_api_key", "text_api_key"),
    "api_keys": ("api_key",),
    "tryon_settings": ("api_key",),
}


def encrypt_existing(engine) -> int:
    """Startup migration: encrypt plaintext keys left from before. Idempotent; returns rows changed."""
    changed = 0
    with engine.begin() as conn:
        for table, cols in ENCRYPTED_COLUMNS.items():
            for col in cols:
                rows = conn.execute(text(
                    f"SELECT id, {col} FROM {table} WHERE {col} IS NOT NULL AND {col} != '' "
                    f"AND {col} NOT LIKE :p"), {"p": PREFIX + "%"}).fetchall()
                for rid, val in rows:
                    conn.execute(text(f"UPDATE {table} SET {col} = :v WHERE id = :id"),
                                 {"v": encrypt(val), "id": rid})
                    changed += 1
    return changed
