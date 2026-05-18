"""Conexao SQLite com inicializacao idempotente."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import get_logger

from .schema import SCHEMA_SQL, SCHEMA_VERSION

log = get_logger(__name__)

_lock = threading.Lock()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Retorna uma conexao sqlite3 inicializada (schema garantido)."""
    path = db_path or get_settings().database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # garante CASCADE em todas as ops
    with _lock:
        _ensure_schema(conn)
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    cur = conn.execute("SELECT value FROM schema_meta WHERE key = 'version'")
    row = cur.fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO schema_meta(key, value) VALUES ('version', ?)",
            (str(SCHEMA_VERSION),),
        )
        log.info("schema_initialized", version=SCHEMA_VERSION)
    else:
        existing = int(row["value"])
        if existing == SCHEMA_VERSION:
            return
        if existing < SCHEMA_VERSION:
            if existing < 3:
                # v2 → v3: popular índice FTS5 com dados históricos
                conn.execute(
                    "INSERT INTO segments_fts(rowid, text) SELECT id, text FROM segments"
                )
                conn.execute(
                    "INSERT INTO realtime_events_fts(rowid, text)"
                    " SELECT id, text FROM realtime_events"
                )
            # v3 → v4: tabelas ai_summaries, ai_topics, ai_highlights
            # (criadas pelo executescript acima via CREATE TABLE IF NOT EXISTS)
            conn.execute(
                "UPDATE schema_meta SET value = ? WHERE key = 'version'",
                (str(SCHEMA_VERSION),),
            )
            log.info("schema_migrated", from_version=existing, to_version=SCHEMA_VERSION)
        else:
            log.warning(
                "schema_version_mismatch_downgrade",
                existing=existing,
                expected=SCHEMA_VERSION,
            )
