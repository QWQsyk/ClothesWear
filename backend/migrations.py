"""
Tiny additive migrations for the SQLite file: create_all() adds new tables but
never new columns on existing ones, so add those here (idempotent).
"""
from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

# table -> {column: SQL type + default}
ADDED_COLUMNS = {
    "garments": {
        "tags_confirmed": "BOOLEAN DEFAULT 0",
        "target_gender": "VARCHAR(20) DEFAULT 'unisex'",
    },
    "user_profile": {"gender": "VARCHAR(20) DEFAULT 'unisex'", "thermal_bias": "FLOAT DEFAULT 0"},
    "ai_settings": {"text_base_url": "VARCHAR(300) DEFAULT ''", "text_api_key": "VARCHAR(300) DEFAULT ''"},
    "outfits": {"source": "VARCHAR(20) DEFAULT 'rules'", "theme": "VARCHAR(200) DEFAULT ''"},
    "outfit_feedback": {"reason": "VARCHAR(20) DEFAULT ''", "detail": "JSON"},
    "users": {"is_active": "BOOLEAN DEFAULT 1", "must_change_password": "BOOLEAN DEFAULT 0"},
}

# per-user tables (accounts): owner column, filled for old rows by claim_unowned_rows()
OWNED_TABLES = ["garments", "user_profile", "outfits", "calendar_logs", "ai_settings", "api_keys",
                "outfit_feedback", "tryon_settings"]
for _t in OWNED_TABLES:
    ADDED_COLUMNS.setdefault(_t, {})["user_id"] = "INTEGER"


def ensure_columns(engine: Engine) -> None:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, cols in ADDED_COLUMNS.items():
            if table not in tables:
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    if name == "user_id":
                        conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_user_id ON {table} (user_id)"))
        if "calendar_logs" in tables:
            # one entry per day used to be global; with accounts it's one per user per day
            idx = {i["name"]: i for i in insp.get_indexes("calendar_logs")}
            old = idx.get("ix_calendar_logs_wear_date")
            if old and old.get("unique"):
                conn.execute(text("DROP INDEX ix_calendar_logs_wear_date"))
                conn.execute(text("CREATE INDEX ix_calendar_logs_wear_date ON calendar_logs (wear_date)"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_calendar_user_date "
                              "ON calendar_logs (user_id, wear_date)"))


def claim_unowned_rows(db, user_id: int) -> dict:
    """Give every row created before accounts existed to the first (owner) account."""
    counts = {}
    for t in OWNED_TABLES:
        res = db.execute(text(f"UPDATE {t} SET user_id = :u WHERE user_id IS NULL"), {"u": user_id})
        counts[t] = res.rowcount
    db.commit()
    return counts
