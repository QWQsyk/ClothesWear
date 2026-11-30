"""API keys are encrypted at rest and decrypted transparently."""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.auth import system_scope
from backend.database import Base
from backend.models import AISettings, ApiKey, TryOnSettings
from backend.services import key_vault, secret_box


def _db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def test_keys_stored_encrypted_and_read_back_plain():
    engine, db = _db()
    with system_scope():
        db.add_all([AISettings(openai_api_key="sk-ai-secret", text_api_key="sk-text-secret"),
                    ApiKey(api_key="sk-saved-secret", base_url="https://api.deepseek.com"),
                    TryOnSettings(api_key="ark-secret")])
        db.commit()
        db.expire_all()
        assert db.query(AISettings).one().openai_api_key == "sk-ai-secret"
        assert db.query(TryOnSettings).one().api_key == "ark-secret"
        assert key_vault.find_key(db, "sk-saved-secret") is not None  # lookup still works
        assert key_vault.find_key(db, "sk-other") is None
    with engine.connect() as c:
        raw = [r[0] for r in c.execute(text(
            "SELECT openai_api_key FROM ai_settings UNION ALL SELECT text_api_key FROM ai_settings "
            "UNION ALL SELECT api_key FROM api_keys UNION ALL SELECT api_key FROM tryon_settings"))]
    assert all(v.startswith("enc:v1:") and "secret" not in v for v in raw)


def test_plaintext_from_before_is_migrated():
    engine, db = _db()
    with engine.begin() as c:
        c.execute(text("INSERT INTO api_keys (id, label, base_url, api_key) VALUES (1, 'x', '', 'sk-legacy')"))
        c.execute(text("INSERT INTO ai_settings (id, openai_api_key, text_api_key) VALUES (1, '', 'sk-old-text')"))
    with system_scope():
        assert db.query(ApiKey).one().api_key == "sk-legacy"  # readable before migration too
    assert secret_box.encrypt_existing(engine) == 2
    assert secret_box.encrypt_existing(engine) == 0  # idempotent; empty values left alone
    with engine.connect() as c:
        assert c.execute(text("SELECT api_key FROM api_keys")).scalar().startswith("enc:v1:")
        assert c.execute(text("SELECT openai_api_key FROM ai_settings")).scalar() == ""
    db.expire_all()
    with system_scope():
        assert db.query(ApiKey).one().api_key == "sk-legacy"


def test_wrong_secret_reads_as_empty(monkeypatch):
    token = secret_box.encrypt("sk-x")
    monkeypatch.setenv("CW_SECRET_KEY", "a-different-secret")
    secret_box._fernet.cache_clear()
    try:
        assert secret_box.decrypt(token) == ""
    finally:
        monkeypatch.undo()
        secret_box._fernet.cache_clear()
    assert secret_box.decrypt(token) == "sk-x"
