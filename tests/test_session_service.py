"""Testes de SessionService: list, FTS5, detail, reexport."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.core.events import JobStatus
from app.database.connection import get_connection
from app.database.repositories import (
    JobRepository,
    MediaRepository,
    SegmentRepository,
)
from app.database.session_service import SessionDetail, SessionRow, SessionService
from app.transcription.schemas import Segment, TranscriptionResult


# ── Fixture de banco populado ─────────────────────────────────────────────────

@pytest.fixture()
def populated_db(tmp_db_path: Path, sample_result) -> Path:
    """Banco com 1 job batch concluído e 1 sessão realtime finalizada."""
    conn = get_connection(tmp_db_path)

    # Batch
    media_id = MediaRepository(conn).upsert(sample_result.media)
    job_id = "job-svc-001"
    JobRepository(conn).create(job_id, media_id, sample_result.params)
    JobRepository(conn).set_status(job_id, JobStatus.COMPLETED)
    SegmentRepository(conn).save_result(job_id, sample_result)

    # Realtime
    rt_id = "rt-svc-001"
    conn.execute(
        "INSERT INTO realtime_sessions(id, profile, provider, model, language, source, status)"
        " VALUES (?, 'balanced', 'local', 'distil-large-v3', 'pt', 'mic', 'finished')",
        (rt_id,),
    )
    conn.execute(
        "INSERT INTO realtime_events"
        "(session_id, seg_index, revision, start_sec, end_sec, text, is_partial, is_final)"
        " VALUES (?, 0, 0, 0.0, 2.5, 'segmento realtime teste', 0, 1)",
        (rt_id,),
    )
    conn.close()
    return tmp_db_path


# ── Testes de list_sessions ───────────────────────────────────────────────────

def test_list_sessions_returns_both_types(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    rows = svc.list_sessions()
    source_types = {r.source_type for r in rows}
    assert "batch" in source_types
    assert "realtime" in source_types


def test_list_sessions_pagination(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    page1 = svc.list_sessions(limit=1, offset=0)
    page2 = svc.list_sessions(limit=1, offset=1)
    assert len(page1) == 1
    assert len(page2) == 1
    assert page1[0].source_id != page2[0].source_id


def test_list_sessions_empty_on_new_db(tmp_db_path: Path) -> None:
    svc = SessionService(tmp_db_path)
    assert svc.list_sessions() == []


# ── Testes de busca FTS5 ──────────────────────────────────────────────────────

def test_fts5_search_batch(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    rows = svc.list_sessions(search="mundo")
    assert any(r.source_type == "batch" for r in rows)


def test_fts5_search_realtime(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    rows = svc.list_sessions(search="realtime")
    assert any(r.source_type == "realtime" for r in rows)


def test_fts5_search_no_match(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    rows = svc.list_sessions(search="xyzpalabranaoexiste")
    assert rows == []


def test_fts5_search_empty_string_returns_all(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    all_rows = svc.list_sessions()
    searched = svc.list_sessions(search="")
    assert len(searched) == len(all_rows)


# ── Testes de get_session_detail ──────────────────────────────────────────────

def test_get_detail_batch(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    detail = svc.get_session_detail("batch", "job-svc-001")
    assert isinstance(detail, SessionDetail)
    assert detail.row.source_type == "batch"
    assert len(detail.segments) == 3
    assert detail.segments[0].text == "Ola, mundo."


def test_get_detail_realtime(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    detail = svc.get_session_detail("realtime", "rt-svc-001")
    assert isinstance(detail, SessionDetail)
    assert detail.row.source_type == "realtime"
    assert len(detail.segments) == 1
    assert "realtime" in detail.segments[0].text


def test_get_detail_not_found_raises(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    with pytest.raises(ValueError, match="não encontrada"):
        svc.get_session_detail("batch", "nao-existe")


# ── Testes de reexport ────────────────────────────────────────────────────────

def test_reexport_batch_txt(populated_db: Path, tmp_path: Path) -> None:
    svc = SessionService(populated_db)
    dest = tmp_path / "saida"
    svc.reexport("batch", "job-svc-001", "txt", dest)
    out = dest.with_suffix(".txt")
    assert out.exists()
    content = out.read_text(encoding="utf-8")
    assert "Ola, mundo." in content


def test_reexport_batch_srt(populated_db: Path, tmp_path: Path) -> None:
    svc = SessionService(populated_db)
    dest = tmp_path / "saida"
    svc.reexport("batch", "job-svc-001", "srt", dest)
    assert dest.with_suffix(".srt").exists()


def test_reexport_realtime_txt(populated_db: Path, tmp_path: Path) -> None:
    svc = SessionService(populated_db)
    dest = tmp_path / "rt-saida"
    svc.reexport("realtime", "rt-svc-001", "txt", dest)
    out = dest.with_suffix(".txt")
    assert out.exists()
    assert "realtime" in out.read_text(encoding="utf-8")


def test_session_row_fields(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    rows = svc.list_sessions()
    for r in rows:
        assert isinstance(r, SessionRow)
        assert r.source_type in ("batch", "realtime")
        assert r.source_id
        assert r.title
        assert r.status


# ── Testes de delete_session ──────────────────────────────────────────────────

def test_delete_batch_session(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    svc.delete_session("batch", "job-svc-001")
    rows = svc.list_sessions()
    assert not any(r.source_id == "job-svc-001" for r in rows)


def test_delete_batch_removes_segments(populated_db: Path) -> None:
    from app.database.connection import get_connection

    svc = SessionService(populated_db)
    svc.delete_session("batch", "job-svc-001")
    conn = get_connection(populated_db)
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM segments WHERE job_id = 'job-svc-001'"
    ).fetchone()["c"]
    assert count == 0
    conn.close()


def test_delete_batch_cleans_fts(populated_db: Path) -> None:
    from app.database.connection import get_connection

    svc = SessionService(populated_db)
    # Confirma que está indexado antes
    conn = get_connection(populated_db)
    before = conn.execute(
        "SELECT COUNT(*) AS c FROM segments_fts WHERE segments_fts MATCH 'mundo'"
    ).fetchone()["c"]
    conn.close()
    assert before >= 1

    svc.delete_session("batch", "job-svc-001")

    conn = get_connection(populated_db)
    after = conn.execute(
        "SELECT COUNT(*) AS c FROM segments_fts WHERE segments_fts MATCH 'mundo'"
    ).fetchone()["c"]
    conn.close()
    assert after == 0


def test_delete_realtime_session(populated_db: Path) -> None:
    svc = SessionService(populated_db)
    svc.delete_session("realtime", "rt-svc-001")
    rows = svc.list_sessions()
    assert not any(r.source_id == "rt-svc-001" for r in rows)


def test_delete_realtime_removes_events(populated_db: Path) -> None:
    from app.database.connection import get_connection

    svc = SessionService(populated_db)
    svc.delete_session("realtime", "rt-svc-001")
    conn = get_connection(populated_db)
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM realtime_events WHERE session_id = 'rt-svc-001'"
    ).fetchone()["c"]
    assert count == 0
    conn.close()


def test_delete_nonexistent_does_not_raise(populated_db: Path) -> None:
    """Deletar ID inexistente deve ser silencioso (DELETE sem linhas)."""
    svc = SessionService(populated_db)
    svc.delete_session("batch", "nao-existe-nunca")


def test_delete_batch_removes_media_if_orphan(populated_db: Path) -> None:
    """media_files sem outros jobs deve ser removido junto."""
    from app.database.connection import get_connection

    svc = SessionService(populated_db)
    svc.delete_session("batch", "job-svc-001")
    conn = get_connection(populated_db)
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM media_files WHERE path = '/tmp/example.mp4'"
    ).fetchone()["c"]
    conn.close()
    assert count == 0


def test_delete_batch_keeps_media_if_shared(populated_db: Path, sample_result) -> None:
    """media_files referenciado por outro job NÃO deve ser removido."""
    from app.database.connection import get_connection
    from app.database.repositories import JobRepository, MediaRepository, SegmentRepository

    conn = get_connection(populated_db)
    # Insere um segundo job no mesmo media
    media_id = MediaRepository(conn).upsert(sample_result.media)
    JobRepository(conn).create("job-svc-002", media_id, sample_result.params)
    SegmentRepository(conn).save_result("job-svc-002", sample_result)
    conn.close()

    svc = SessionService(populated_db)
    svc.delete_session("batch", "job-svc-001")

    conn = get_connection(populated_db)
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM media_files WHERE path = '/tmp/example.mp4'"
    ).fetchone()["c"]
    conn.close()
    assert count == 1  # ainda referenciado por job-svc-002
