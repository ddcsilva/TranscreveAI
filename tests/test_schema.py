"""Testes de schema v4: FTS5, triggers, session_summaries, tabelas AI."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.database.connection import get_connection
from app.database.schema import SCHEMA_VERSION


def test_schema_version_is_3() -> None:
    assert SCHEMA_VERSION == 4


def test_schema_creates_version_3(tmp_db_path: Path) -> None:
    conn = get_connection(tmp_db_path)
    row = conn.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()
    assert row["value"] == "4"
    conn.close()


def test_fts5_tables_exist(tmp_db_path: Path) -> None:
    conn = get_connection(tmp_db_path)
    tables = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','shadow')"
        ).fetchall()
    }
    assert "segments_fts" in tables
    assert "realtime_events_fts" in tables
    conn.close()


def test_session_summaries_table_exists(tmp_db_path: Path) -> None:
    conn = get_connection(tmp_db_path)
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='session_summaries'"
    ).fetchone()
    assert row is not None
    conn.close()


def test_session_summaries_unique_constraint(tmp_db_path: Path) -> None:
    conn = get_connection(tmp_db_path)
    conn.execute(
        "INSERT INTO session_summaries(source_type, source_id) VALUES ('batch','job-1')"
    )
    with pytest.raises(Exception):
        conn.execute(
            "INSERT INTO session_summaries(source_type, source_id) VALUES ('batch','job-1')"
        )
    conn.close()


def test_fts5_triggers_on_insert(tmp_db_path: Path, sample_result) -> None:
    """Segmentos inseridos via trigger devem aparecer no FTS5."""
    from app.core.events import JobStatus
    from app.database.repositories import (
        JobRepository,
        MediaRepository,
        SegmentRepository,
    )

    conn = get_connection(tmp_db_path)
    media_id = MediaRepository(conn).upsert(sample_result.media)
    job_id = "job-fts-test"
    JobRepository(conn).create(job_id, media_id, sample_result.params)
    SegmentRepository(conn).save_result(job_id, sample_result)

    # FTS5 deve indexar o texto dos segmentos
    rows = conn.execute(
        "SELECT rowid FROM segments_fts WHERE segments_fts MATCH 'mundo'"
    ).fetchall()
    assert len(rows) >= 1
    conn.close()


def test_fts5_triggers_on_delete(tmp_db_path: Path, sample_result) -> None:
    """Após deletar segmentos, FTS5 não deve mais encontrá-los."""
    from app.database.repositories import (
        JobRepository,
        MediaRepository,
        SegmentRepository,
    )

    conn = get_connection(tmp_db_path)
    media_id = MediaRepository(conn).upsert(sample_result.media)
    job_id = "job-fts-del"
    JobRepository(conn).create(job_id, media_id, sample_result.params)
    SegmentRepository(conn).save_result(job_id, sample_result)

    # Confirma que está indexado
    assert conn.execute(
        "SELECT COUNT(*) AS c FROM segments_fts WHERE segments_fts MATCH 'mundo'"
    ).fetchone()["c"] >= 1

    # Re-salva com segmentos vazios (efetivamente deleta os anteriores)
    from app.transcription.schemas import TranscriptionResult

    empty = sample_result.model_copy(update={"segments": [], "speakers": []})
    SegmentRepository(conn).save_result(job_id, empty)

    # FTS5 não deve mais encontrar
    assert (
        conn.execute(
            "SELECT COUNT(*) AS c FROM segments_fts WHERE segments_fts MATCH 'mundo'"
        ).fetchone()["c"]
        == 0
    )
    conn.close()


def test_migration_v2_to_v3_backfills_fts(tmp_db_path: Path, sample_result) -> None:
    """Simula DB em v2 com dados: migrar para v3 deve preencher FTS."""
    import sqlite3

    from app.database.schema import SCHEMA_SQL

    # Cria DB com schema v2 (sem FTS) e insere dados manualmente
    raw = sqlite3.connect(str(tmp_db_path), check_same_thread=False, isolation_level=None)
    raw.row_factory = sqlite3.Row
    # Aplica schema (vai criar tabelas v3 tb, mas fingimos que é v2)
    raw.executescript(SCHEMA_SQL)
    # Força versão = 2
    raw.execute("INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('version','2')")

    # Insere dados na tabela segments (sem passar pelos triggers pois a FTS foi criada depois)
    raw.execute(
        "INSERT INTO media_files(path, duration_sec, sample_rate, channels, codec, size_bytes)"
        " VALUES ('/tmp/x.mp3', 10.0, 16000, 1, 'mp3', 1024)"
    )
    media_id = raw.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    raw.execute(
        "INSERT INTO transcription_jobs(id, media_file_id, status, model, device, compute_type)"
        " VALUES ('job-legacy', ?, 'completed', 'small', 'cpu', 'int8')",
        (media_id,),
    )
    raw.execute(
        "INSERT INTO segments(job_id, idx, start_sec, end_sec, text)"
        " VALUES ('job-legacy', 0, 0.0, 2.0, 'texto legado para busca')"
    )
    # Limpa FTS (simula v2 sem FTS populada)
    raw.execute("DELETE FROM segments_fts")
    raw.close()

    # Abre com get_connection — deve migrar para v4 e popular FTS
    conn = get_connection(tmp_db_path)
    version = conn.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()["value"]
    assert version == "4"

    hits = conn.execute(
        "SELECT rowid FROM segments_fts WHERE segments_fts MATCH 'legado'"
    ).fetchall()
    assert len(hits) >= 1
    conn.close()
