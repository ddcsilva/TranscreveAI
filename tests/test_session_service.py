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


def test_history_restores_words_and_speakers(populated_db, sample_result):
    svc = SessionService(populated_db)
    assert svc.build_result("batch", "job-svc-001") == sample_result
    rt = svc.build_result("realtime", "rt-svc-001")
    assert rt.params.model == "distil-large-v3"
    assert rt.segments[0].text == "segmento realtime teste"


def test_legacy_job_without_metadata(populated_db):
    conn = get_connection(populated_db)
    conn.execute("DELETE FROM result_metadata")
    result = SessionService(populated_db).build_result("batch", "job-svc-001")
    assert result.params.model == "small"
    assert result.segments[0].words[0].text == "Ola,"
    assert result.speakers == ["SPEAKER_00", "SPEAKER_01"]


def test_delete_clears_only_matching_insights(populated_db):
    conn = get_connection(populated_db)
    for source in ("batch", "realtime"):
        conn.execute(
            "INSERT INTO ai_topics(id,session_id,source_type,topic,relevance) VALUES (?, 'job-svc-001', ?, 'teste', 1)",
            (source, source),
        )
    svc = SessionService(populated_db)
    with pytest.raises(ValueError):
        svc.delete_session("wrong", "rt-svc-001")
    assert svc.get_session_detail("realtime", "rt-svc-001").segments
    svc.delete_session("batch", "job-svc-001")
    assert [r[0] for r in conn.execute("SELECT source_type FROM ai_topics")] == ["realtime"]
    assert not conn.execute("SELECT 1 FROM result_metadata").fetchall()


@pytest.mark.asyncio
async def test_insights_from_saved_transcript(populated_db, monkeypatch):
    from unittest.mock import AsyncMock

    from app.core import config
    from app.repositories.ai_repository import AIRepository
    from app.workers.semantic_worker import SemanticWorker

    settings = config.Settings(_env_file=None, data_dir=populated_db.parent)
    monkeypatch.setattr(config, "_settings", settings)
    monkeypatch.setattr(config.Settings, "database_path", property(lambda self: populated_db))
    llm = AsyncMock()
    llm.is_available.return_value = True
    llm.chat.side_effect = [
        "Resumo do trecho",
        "Resumo final",
        '[{"topic":"Exemplo","relevance":0.9}]',
        '[{"content":"Saudação","importance":0.8}]',
    ]
    monkeypatch.setattr("app.llm.factory.create_llm_provider", lambda _: llm)
    worker = SemanticWorker()
    try:
        await worker._run_pipeline("job-svc-001", "batch")
        repo = AIRepository(get_connection(populated_db))
        assert repo.get_final_summary("job-svc-001") == "Resumo final"
        assert repo.get_topics("job-svc-001")[0]["topic"] == "Exemplo"
        assert repo.get_highlights("job-svc-001")[0]["content"] == "Saudação"
        llm.close.assert_awaited_once()
    finally:
        worker.stop()


def test_review_restore_search_exports_and_limit(populated_db, tmp_path):
    from contextlib import closing

    key = ("batch", "job-svc-001")
    with closing(SessionService(populated_db)) as svc:
        for index, word in enumerate(("terça", "quinta", "sexta")):
            assert svc.save_edits(*key, {0: (word, "Ana")}, index, 2) == index + 1
        assert [i for i, _ in svc.versions(*key)] == [3, 2, 0]
        with pytest.raises(ValueError, match="mudou"):
            svc.save_edits(*key, {0: ("concorrente", None)}, 2)
    with closing(SessionService(populated_db)) as svc:
        assert svc.save_edits(*key, {}, 3, restore=2) == 4
        assert svc.list_sessions(search="quinta") and not svc.list_sessions(search="sexta")
        assert not svc.list_sessions(search="mundo")
        for fmt in ("txt", "md", "srt", "vtt", "json"):
            text = svc.reexport(*key, fmt, tmp_path / "out").read_text()
            assert "quinta" in text and "Ana" in text and "sexta" not in text
        assert not svc.build_result(*key).segments[0].words
        svc.save_edits(*key, {}, 4, restore=0)
        assert svc.build_result(*key).segments[0].words
        svc.delete_session(*key)
        assert not svc.list_sessions(search="mundo")
        assert svc.versions(*key) == [(0, "Original")]


def test_only_current_finals_are_searchable(populated_db):
    from contextlib import closing

    key = ("realtime", "rt-svc-001")
    with closing(SessionService(populated_db)) as svc:
        for final, word in [(0, "parcial"), (1, "primeira"), (1, "última")]:
            svc._conn.execute(
                "INSERT INTO realtime_events(session_id,seg_index,revision,start_sec,end_sec,text,is_final) VALUES (?,0,1,0,2,?,?)",
                (key[1], word, final),
            )
        assert not svc.list_sessions(search="parcial")
        assert not svc.list_sessions(search="primeira")
        assert svc.list_sessions(search="última")
        assert len(svc.get_session_detail(*key).segments) == 1
        svc.save_edits(*key, {0: ("revisada", "Alex")}, 0)
        assert svc.build_result(*key).speakers == ["Alex"]
        assert not svc.list_sessions(search="última")
        assert svc.list_sessions(search="revisada")


# ── Busca, ordem e erros ──────────────────────────────────────────────────────


def _add_job(conn, name, path, texts=(), started=None):
    from app.transcription.schemas import (
        MediaInfo,
        Segment,
        TranscriptionParams,
        TranscriptionResult,
    )

    media = MediaInfo(path=path)
    params = TranscriptionParams()
    JobRepository(conn).create(name, MediaRepository(conn).upsert(media), params)
    segments = [Segment(index=i, start=i, end=i + 1, text=t) for i, t in enumerate(texts)]
    SegmentRepository(conn).save_result(
        name, TranscriptionResult(media=media, params=params, segments=segments)
    )
    if started:
        conn.execute("UPDATE transcription_jobs SET created_at=? WHERE id=?", (started, name))


@pytest.mark.parametrize(
    "query,found",
    [
        ("organi", True),
        ("semana organizar", True),
        ("cliente semana", True),
        ("planejamento", True),
        ("REUNIAO", True),
        ("reunião cliente", True),
        ('"organizar a semana"', True),
        ('"semana organizar"', False),
        ("organizar inexistente", False),
        ("pasta", False),
        ("100%", False),
    ],
)
def test_search_by_prefix_any_order_and_file_name(tmp_db_path, query, found):
    conn = get_connection(tmp_db_path)
    _add_job(
        conn,
        "a",
        "/pasta/Reunião de planejamento.mp4",
        ["vamos organizar a semana", "falar com o cliente"],
    )
    assert bool(SessionService(tmp_db_path).list_sessions(search=query)) is found


def test_order_uses_real_time_across_date_formats(tmp_db_path):
    conn = get_connection(tmp_db_path)
    _add_job(conn, "cedo", "/a.wav")
    conn.execute("UPDATE transcription_jobs SET started_at='2026-12-27T08:00:00+00:00'")
    _add_job(conn, "tarde", "/b.wav", started="2026-12-27 20:00:00")
    rows = SessionService(tmp_db_path).list_sessions()
    assert [r.source_id for r in rows] == ["tarde", "cedo"]


def test_database_error_is_not_an_empty_history(populated_db):
    import sqlite3

    service = SessionService(populated_db)
    service._conn.execute("DROP TABLE review_fts")
    with pytest.raises(sqlite3.Error):
        service.list_sessions(search="mundo")


@pytest.mark.asyncio
async def test_insights_progress_only_moves_forward(populated_db, monkeypatch):
    from unittest.mock import AsyncMock

    from app.core import config
    from app.workers.semantic_worker import SemanticWorker

    settings = config.Settings(_env_file=None, data_dir=populated_db.parent)
    monkeypatch.setattr(config, "_settings", settings)
    monkeypatch.setattr(config.Settings, "database_path", property(lambda self: populated_db))
    llm = AsyncMock()
    llm.chat.side_effect = ["a", "b", "[]", "[]"]
    monkeypatch.setattr("app.llm.factory.create_llm_provider", lambda _: llm)
    worker = SemanticWorker()
    seen = []
    worker.insight_progress.connect(lambda ev: seen.append(ev.progress))
    try:
        await worker._run_pipeline("job-svc-001", "batch")
    finally:
        worker.stop()
    assert seen == sorted(seen) and seen[-1] < 1


@pytest.mark.asyncio
async def test_missing_ollama_model_explains_how_to_install(populated_db, monkeypatch):
    from unittest.mock import AsyncMock

    from app.core import config
    from app.workers.semantic_worker import SemanticWorker

    settings = config.Settings(_env_file=None, data_dir=populated_db.parent)
    monkeypatch.setattr(config, "_settings", settings)
    monkeypatch.setattr(config.Settings, "database_path", property(lambda self: populated_db))
    llm = AsyncMock()
    llm.model_available.return_value = False
    monkeypatch.setattr("app.llm.factory.create_llm_provider", lambda _: llm)
    worker = SemanticWorker()
    errors = []
    worker.insights_error.connect(lambda *args: errors.append(args[1]))
    try:
        await worker._run_pipeline("job-svc-001", "batch")
    finally:
        worker.stop()
    assert "ollama pull qwen3:14b" in errors[0]
    llm.chat.assert_not_called()
