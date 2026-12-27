from __future__ import annotations

from pathlib import Path

from app.core.events import JobStatus
from app.database.connection import get_connection
from app.database.repositories import (
    ExportRepository,
    JobRepository,
    MediaRepository,
    SegmentRepository,
)
from app.database.schema import SCHEMA_VERSION


def test_schema_initializes_idempotently(tmp_db_path: Path) -> None:
    conn1 = get_connection(tmp_db_path)
    conn2 = get_connection(tmp_db_path)
    cur = conn2.execute("SELECT value FROM schema_meta WHERE key='version'")
    assert cur.fetchone()["value"] == str(SCHEMA_VERSION)
    conn1.close()
    conn2.close()


def test_full_roundtrip(tmp_db_path: Path, sample_result) -> None:
    conn = get_connection(tmp_db_path)
    media_repo = MediaRepository(conn)
    job_repo = JobRepository(conn)
    seg_repo = SegmentRepository(conn)
    exp_repo = ExportRepository(conn)

    media_id = media_repo.upsert(sample_result.media)
    assert media_id > 0

    # upsert deve atualizar, nao duplicar
    media_id2 = media_repo.upsert(sample_result.media)
    assert media_id == media_id2

    job_id = "job-test-123"
    job_repo.create(job_id, media_id, sample_result.params)
    job_repo.set_status(job_id, JobStatus.RUNNING)
    seg_repo.save_result(job_id, sample_result)
    job_repo.set_status(job_id, JobStatus.COMPLETED)
    exp_repo.record(job_id, "srt", tmp_db_path.parent / "out.srt")

    rows = job_repo.list_recent()
    assert len(rows) == 1
    assert rows[0]["status"] == JobStatus.COMPLETED.value

    segs = conn.execute(
        "SELECT * FROM segments WHERE job_id = ? ORDER BY idx", (job_id,)
    ).fetchall()
    assert len(segs) == 3
    assert segs[0]["text"] == "Ola, mundo."

    words = conn.execute("SELECT COUNT(*) AS c FROM words").fetchone()
    assert words["c"] == 1

    speakers = conn.execute("SELECT speaker_id FROM speakers ORDER BY speaker_id").fetchall()
    assert [s["speaker_id"] for s in speakers] == ["SPEAKER_00", "SPEAKER_01"]
    conn.close()


def test_save_result_is_atomic_replace(tmp_db_path: Path, sample_result) -> None:
    """Re-salvar deve substituir, nao duplicar."""
    conn = get_connection(tmp_db_path)
    media_id = MediaRepository(conn).upsert(sample_result.media)
    job_id = "job-replace"
    JobRepository(conn).create(job_id, media_id, sample_result.params)
    seg_repo = SegmentRepository(conn)
    seg_repo.save_result(job_id, sample_result)
    seg_repo.save_result(job_id, sample_result)
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM segments WHERE job_id = ?", (job_id,)
    ).fetchone()["c"]
    assert count == 3
    conn.close()
