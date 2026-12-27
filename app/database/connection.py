"""Conexão SQLite com migração transacional e cópia consistente antes de atualizar."""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from tempfile import mkstemp

from app.core.config import get_settings

from .schema import SCHEMA_SQL, SCHEMA_VERSION

_lock = threading.Lock()


def _backup(conn: sqlite3.Connection, path: Path, version: int) -> None:
    fd, name = mkstemp(prefix=f"{path.name}.v{version}-", suffix=".bak", dir=path.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(name)) as dest:
            conn.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Não foi possível verificar a cópia do histórico.")
    except Exception:
        Path(name).unlink(missing_ok=True)
        raise


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_settings().database_path
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        with _lock:
            _ensure_schema(conn, path)
    except Exception:
        conn.close()
        raise
    return conn


def _ensure_schema(conn: sqlite3.Connection, path: Path) -> None:
    initialized = conn.execute("SELECT 1 FROM sqlite_master WHERE name='schema_meta'").fetchone()
    row = (
        conn.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()
        if initialized
        else None
    )
    version = int(row[0]) if row else 0
    if version == SCHEMA_VERSION:
        return
    if version > SCHEMA_VERSION:
        raise RuntimeError("Histórico criado por uma versão mais recente do TranscreveAI.")
    if initialized or conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
        _backup(conn, path, version)
    conn.execute("PRAGMA journal_mode=WAL")
    with conn:
        # executescript faz COMMIT implícito antes do script, por isso iniciar nele.
        conn.executescript("BEGIN IMMEDIATE;\n" + SCHEMA_SQL)
        if version < 3:
            conn.execute("INSERT INTO segments_fts(segments_fts) VALUES('rebuild')")
            conn.execute("INSERT INTO realtime_events_fts(realtime_events_fts) VALUES('rebuild')")
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key,value) VALUES ('version',?)",
            (str(SCHEMA_VERSION),),
        )
