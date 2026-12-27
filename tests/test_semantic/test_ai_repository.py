"""Testes para AIRepository usando SQLite in-memory."""

from __future__ import annotations

import sqlite3 as _sqlite3

import pytest

from app.ai_pipeline.pipeline import ChunkSummaryResult, SummarizationResult
from app.database.schema import SCHEMA_SQL
from app.repositories.ai_repository import AIRepository
from app.semantic.highlight_extractor import Highlight
from app.semantic.topic_extractor import Topic

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture()
def conn() -> _sqlite3.Connection:
    c = _sqlite3.connect(":memory:")
    c.row_factory = _sqlite3.Row
    c.executescript(SCHEMA_SQL)
    return c


@pytest.fixture()
def repo(conn: _sqlite3.Connection) -> AIRepository:
    return AIRepository(conn)


def _make_result(
    session_id: str = "sess-1",
    n_chunks: int = 2,
    source_type: str = "batch",
) -> SummarizationResult:
    chunk_summaries = [
        ChunkSummaryResult(
            chunk_id=f"chunk_{session_id}_{i:03d}",
            session_id=session_id,
            content=f"Resumo do trecho {i}",
            model_used="test-model",
        )
        for i in range(n_chunks)
    ]
    return SummarizationResult(
        session_id=session_id,
        source_type=source_type,  # type: ignore[arg-type]
        chunk_summaries=chunk_summaries,
        final_summary="Resumo final da sessão.",
        model_used="test-model",
    )


# ── Summaries ─────────────────────────────────────────────────────────────────


def test_save_summaries_persists_chunk_and_final(repo: AIRepository) -> None:
    result = _make_result(n_chunks=3)
    repo.save_summaries(result)

    rows = repo.get_summaries("sess-1")
    types = [r["summary_type"] for r in rows]
    assert types.count("chunk") == 3
    assert types.count("final") == 1


def test_get_final_summary_returns_correct(repo: AIRepository) -> None:
    repo.save_summaries(_make_result())
    text = repo.get_final_summary("sess-1")
    assert text == "Resumo final da sessão."


def test_get_final_summary_missing_returns_none(repo: AIRepository) -> None:
    assert repo.get_final_summary("nao-existe") is None


def test_save_summaries_is_idempotent(repo: AIRepository) -> None:
    """Segunda chamada substitui os registros anteriores da mesma sessão."""
    repo.save_summaries(_make_result(n_chunks=2))
    repo.save_summaries(_make_result(n_chunks=4))  # substitui

    rows = repo.get_summaries("sess-1")
    chunk_rows = [r for r in rows if r["summary_type"] == "chunk"]
    assert len(chunk_rows) == 4  # apenas os novos


def test_get_summaries_filter_by_type(repo: AIRepository) -> None:
    repo.save_summaries(_make_result(n_chunks=2))
    final_rows = repo.get_summaries("sess-1", summary_type="final")
    assert len(final_rows) == 1
    assert final_rows[0]["summary_type"] == "final"


# ── Topics ────────────────────────────────────────────────────────────────────


def test_save_topics_persists_all(repo: AIRepository) -> None:
    topics = [Topic("AWS", 0.9), Topic("DevOps", 0.7)]
    repo.save_topics("sess-1", "batch", topics)
    rows = repo.get_topics("sess-1")
    assert len(rows) == 2


def test_get_topics_sorted_by_relevance(repo: AIRepository) -> None:
    topics = [Topic("Baixa", 0.3), Topic("Alta", 0.95), Topic("Média", 0.6)]
    repo.save_topics("sess-1", "batch", topics)
    rows = repo.get_topics("sess-1")
    relevances = [r["relevance"] for r in rows]
    assert relevances == sorted(relevances, reverse=True)


def test_save_topics_is_idempotent(repo: AIRepository) -> None:
    repo.save_topics("sess-1", "batch", [Topic("Old", 0.5)])
    repo.save_topics("sess-1", "batch", [Topic("New A", 0.9), Topic("New B", 0.7)])
    rows = repo.get_topics("sess-1")
    assert len(rows) == 2
    assert rows[0]["topic"] == "New A"


# ── Highlights ────────────────────────────────────────────────────────────────


def test_save_highlights_persists_all(repo: AIRepository) -> None:
    hl = [
        Highlight("Decisão X", 10.0, 40.0, 0.9),
        Highlight("Prazo Y", 60.0, 90.0, 0.75),
    ]
    repo.save_highlights("sess-1", "batch", hl)
    rows = repo.get_highlights("sess-1")
    assert len(rows) == 2


def test_get_highlights_sorted_by_importance(repo: AIRepository) -> None:
    hl = [Highlight("C", 0.0, 10.0, 0.6), Highlight("A", 10.0, 20.0, 0.95)]
    repo.save_highlights("sess-1", "batch", hl)
    rows = repo.get_highlights("sess-1")
    importances = [r["importance"] for r in rows]
    assert importances == sorted(importances, reverse=True)


def test_save_highlights_is_idempotent(repo: AIRepository) -> None:
    repo.save_highlights("sess-1", "batch", [Highlight("Old", 0.0, 10.0, 0.7)])
    repo.save_highlights("sess-1", "batch", [Highlight("New", 0.0, 10.0, 0.9)])
    rows = repo.get_highlights("sess-1")
    assert len(rows) == 1
    assert rows[0]["content"] == "New"


# ── insights_ready / delete_insights ─────────────────────────────────────────


def test_insights_ready_false_when_nothing(repo: AIRepository) -> None:
    assert repo.insights_ready("sess-empty") is False


def test_insights_ready_false_missing_highlights(repo: AIRepository) -> None:
    repo.save_summaries(_make_result())
    repo.save_topics("sess-1", "batch", [Topic("T", 0.9)])
    # sem highlights
    assert repo.insights_ready("sess-1") is False


def test_insights_ready_true_when_all_present(repo: AIRepository) -> None:
    repo.save_summaries(_make_result())
    repo.save_topics("sess-1", "batch", [Topic("T", 0.9)])
    repo.save_highlights("sess-1", "batch", [Highlight("H", 0.0, 10.0, 0.8)])
    assert repo.insights_ready("sess-1") is True


def test_delete_insights_removes_all(repo: AIRepository) -> None:
    repo.save_summaries(_make_result())
    repo.save_topics("sess-1", "batch", [Topic("T", 0.9)])
    repo.save_highlights("sess-1", "batch", [Highlight("H", 0.0, 10.0, 0.8)])
    assert repo.insights_ready("sess-1") is True

    repo.delete_insights("sess-1")
    assert repo.insights_ready("sess-1") is False
    assert repo.get_final_summary("sess-1") is None
    assert repo.get_topics("sess-1") == []
    assert repo.get_highlights("sess-1") == []


def test_insights_rollback_and_deleted_session(repo, conn):
    conn.execute(
        "INSERT INTO realtime_sessions(id, profile, provider, status) VALUES ('sess-1', 'economy', 'local', 'finished')"
    )
    conn.commit()
    result = _make_result(source_type="realtime")
    repo.save_insights(result, [Topic("A", 0.8)], [])
    result.final_summary = "Substituição"
    with pytest.raises(_sqlite3.IntegrityError):
        repo.save_insights(result, [Topic("B", 0.9)], [Highlight("inválido", 1, 0, 0.8)])
    assert repo.get_final_summary("sess-1") == "Resumo final da sessão."
    assert repo.get_topics("sess-1")[0]["topic"] == "A"
    with pytest.raises(ValueError, match="excluída"):
        repo.save_insights(_make_result("inexistente"), [], [])


def test_analysis_ignores_superseded_requests_and_edits(conn):
    conn.execute(
        "INSERT INTO realtime_sessions(id,profile,provider,status) VALUES('sess-1','balanced','local','finished')"
    )
    conn.commit()
    repo = AIRepository(conn, "realtime")
    result = _make_result(source_type="realtime")
    first = repo.start_analysis("sess-1", 0)
    active = repo.start_analysis("sess-1", 0)
    repo.save_insights(result, [], [], request=active)
    with pytest.raises(ValueError, match="substituído"):
        repo.save_insights(result, [], [], request=first)
    later = repo.start_analysis("sess-1", 0)
    conn.execute(
        "INSERT INTO review_versions(source_type,source_id,revision,changes) VALUES('realtime','sess-1',1,'{}')"
    )
    conn.commit()
    with pytest.raises(ValueError, match="mudou"):
        repo.save_insights(result, [], [], request=later)
    assert repo.revisions("sess-1") == (0, 1)
    assert repo.get_final_summary("sess-1") == result.final_summary
    assert AIRepository(conn, "batch").get_final_summary("sess-1") is None
