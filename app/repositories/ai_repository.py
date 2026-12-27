"""Repositório CRUD para dados da camada AI (summaries, topics, highlights)."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Literal

from app.ai_pipeline.pipeline import SummarizationResult
from app.database.reviews import current_revision
from app.semantic.highlight_extractor import Highlight
from app.semantic.topic_extractor import Topic


class AIRepository:
    """Persiste e recupera dados produzidos pela Semantic Intelligence Layer.

    Segue o padrão ``__init__(conn: sqlite3.Connection)`` dos demais repositórios.
    Todas as escritas são executadas em transação explícita com rollback automático.
    """

    def __init__(self, conn: sqlite3.Connection, source_type: str | None = None) -> None:
        self.conn = conn
        self.source_type = source_type

    def start_analysis(self, session_id: str, revision: int) -> str:
        request = uuid.uuid4().hex
        table = "transcription_jobs" if self.source_type == "batch" else "realtime_sessions"
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if (
                not self.conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (session_id,)).fetchone()
                or current_revision(self.conn, self.source_type, session_id) != revision
            ):
                raise ValueError("Sessão alterada. Confira o texto antes de analisar.")
            self.conn.execute(
                """INSERT INTO analysis_state(source_type,source_id,request_id)
                VALUES (?,?,?) ON CONFLICT(source_type,source_id)
                DO UPDATE SET request_id=excluded.request_id""",
                (self.source_type, session_id, request),
            )
        return request

    def revisions(self, sid):
        row = self.conn.execute(
            "SELECT revision FROM analysis_state WHERE source_type=? AND source_id=?",
            (self.source_type, sid),
        ).fetchone()
        return (row[0] or 0 if row else 0), current_revision(self.conn, self.source_type, sid)

    def save_insights(
        self,
        result: SummarizationResult,
        topics: list[Topic],
        highlights: list[Highlight],
        *,
        request: str | None = None,
        revision: int = 0,
    ) -> None:
        """Substitui o conjunto completo sem recriar dados de uma sessão já excluída."""
        table = "transcription_jobs" if result.source_type == "batch" else "realtime_sessions"
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if not self.conn.execute(
                f"SELECT 1 FROM {table} WHERE id = ?", (result.session_id,)
            ).fetchone():
                raise ValueError("A sessão foi excluída.")
            if current_revision(self.conn, result.source_type, result.session_id) != revision:
                raise ValueError("A transcrição mudou. Refaça a análise para a versão atual.")
            if request is not None:
                cur = self.conn.execute(
                    """UPDATE analysis_state SET revision=?,request_id=NULL
                    WHERE source_type=? AND source_id=? AND request_id=?""",
                    (revision, result.source_type, result.session_id, request),
                )
                if not cur.rowcount:
                    raise ValueError("Pedido de análise substituído.")
            self.save_summaries(result)
            self.save_topics(result.session_id, result.source_type, topics)
            self.save_highlights(result.session_id, result.source_type, highlights)

    # ── Summaries ─────────────────────────────────────────────────────────────

    def save_summaries(self, result: SummarizationResult) -> None:
        """Persiste chunk summaries + final summary de um SummarizationResult.

        Substitui registros anteriores da mesma sessão/source_type (idempotente).
        Usa ``executemany`` para inserir todos os chunks em uma única transação.
        """
        now = datetime.now(UTC).isoformat()
        chunk_rows = [
            (
                uuid.uuid4().hex,
                result.session_id,
                result.source_type,
                cs.chunk_id,
                cs.content,
                result.model_used,
                now,
            )
            for cs in result.chunk_summaries
        ]
        self.conn.execute("SAVEPOINT ai_write")
        try:
            self.conn.execute(
                "DELETE FROM ai_summaries WHERE session_id = ? AND source_type = ?",
                (result.session_id, result.source_type),
            )
            if chunk_rows:
                self.conn.executemany(
                    """INSERT INTO ai_summaries
                       (id, session_id, source_type, chunk_id, summary_type, content, model_used, created_at)
                       VALUES (?, ?, ?, ?, 'chunk', ?, ?, ?)""",
                    chunk_rows,
                )
            self.conn.execute(
                """INSERT INTO ai_summaries
                   (id, session_id, source_type, chunk_id, summary_type, content, model_used, created_at)
                   VALUES (?, ?, ?, NULL, 'final', ?, ?, ?)""",
                (
                    uuid.uuid4().hex,
                    result.session_id,
                    result.source_type,
                    result.final_summary,
                    result.model_used,
                    now,
                ),
            )
            self.conn.execute("RELEASE ai_write")
        except Exception:
            self.conn.execute("ROLLBACK TO ai_write")
            self.conn.execute("RELEASE ai_write")
            raise

    def get_final_summary(self, session_id: str) -> str | None:
        """Retorna o texto do resumo final de uma sessão, ou ``None`` se não existir."""
        cur = self.conn.execute(
            "SELECT content FROM ai_summaries WHERE session_id = ? AND source_type=COALESCE(?,source_type) AND summary_type = 'final'",
            (session_id, self.source_type),
        )
        row = cur.fetchone()
        return str(row["content"]) if row else None

    def get_summaries(
        self,
        session_id: str,
        *,
        summary_type: Literal["chunk", "intermediate", "final"] | None = None,
    ) -> list[sqlite3.Row]:
        """Retorna todos os registros de ai_summaries para uma sessão."""
        if summary_type:
            cur = self.conn.execute(
                "SELECT * FROM ai_summaries WHERE session_id = ? AND source_type=COALESCE(?,source_type) AND summary_type = ?"
                " ORDER BY created_at",
                (session_id, self.source_type, summary_type),
            )
        else:
            cur = self.conn.execute(
                "SELECT * FROM ai_summaries WHERE session_id = ? AND source_type=COALESCE(?,source_type) ORDER BY created_at",
                (session_id, self.source_type),
            )
        return cur.fetchall()

    # ── Topics ────────────────────────────────────────────────────────────────

    def save_topics(
        self,
        session_id: str,
        source_type: Literal["batch", "realtime"],
        topics: list[Topic],
    ) -> None:
        """Persiste tópicos. Substitui registros anteriores (idempotente)."""
        now = datetime.now(UTC).isoformat()
        rows = [
            (uuid.uuid4().hex, session_id, source_type, t.topic, t.relevance, now) for t in topics
        ]
        self.conn.execute("SAVEPOINT ai_write")
        try:
            self.conn.execute(
                "DELETE FROM ai_topics WHERE session_id = ? AND source_type = ?",
                (session_id, source_type),
            )
            if rows:
                self.conn.executemany(
                    """INSERT INTO ai_topics(id, session_id, source_type, topic, relevance, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    rows,
                )
            self.conn.execute("RELEASE ai_write")
        except Exception:
            self.conn.execute("ROLLBACK TO ai_write")
            self.conn.execute("RELEASE ai_write")
            raise

    def get_topics(self, session_id: str) -> list[sqlite3.Row]:
        """Retorna tópicos de uma sessão ordenados por relevância decrescente."""
        cur = self.conn.execute(
            "SELECT * FROM ai_topics WHERE session_id = ? AND source_type=COALESCE(?,source_type) ORDER BY relevance DESC",
            (session_id, self.source_type),
        )
        return cur.fetchall()

    # ── Highlights ────────────────────────────────────────────────────────────

    def save_highlights(
        self,
        session_id: str,
        source_type: Literal["batch", "realtime"],
        highlights: list[Highlight],
    ) -> None:
        """Persiste highlights. Substitui registros anteriores (idempotente)."""
        now = datetime.now(UTC).isoformat()
        rows = [
            (
                uuid.uuid4().hex,
                session_id,
                source_type,
                h.start_seconds,
                h.end_seconds,
                h.content,
                h.importance,
                now,
            )
            for h in highlights
        ]
        self.conn.execute("SAVEPOINT ai_write")
        try:
            self.conn.execute(
                "DELETE FROM ai_highlights WHERE session_id = ? AND source_type = ?",
                (session_id, source_type),
            )
            if rows:
                self.conn.executemany(
                    """INSERT INTO ai_highlights
                       (id, session_id, source_type, start_seconds, end_seconds,
                        content, importance, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    rows,
                )
            self.conn.execute("RELEASE ai_write")
        except Exception:
            self.conn.execute("ROLLBACK TO ai_write")
            self.conn.execute("RELEASE ai_write")
            raise

    def get_highlights(self, session_id: str) -> list[sqlite3.Row]:
        """Retorna highlights de uma sessão ordenados por importância decrescente."""
        cur = self.conn.execute(
            "SELECT * FROM ai_highlights WHERE session_id = ? AND source_type=COALESCE(?,source_type) ORDER BY importance DESC",
            (session_id, self.source_type),
        )
        return cur.fetchall()

    # ── Status ────────────────────────────────────────────────────────────────

    def insights_ready(self, session_id: str) -> bool:
        """Retorna True se a sessão tem resumo final, tópicos e highlights persistidos."""
        checks = (
            "SELECT 1 FROM ai_summaries WHERE session_id = ? AND source_type=COALESCE(?,source_type) AND summary_type = 'final' LIMIT 1",
            "SELECT 1 FROM ai_topics    WHERE session_id = ? AND source_type=COALESCE(?,source_type) LIMIT 1",
            "SELECT 1 FROM ai_highlights WHERE session_id = ? AND source_type=COALESCE(?,source_type) LIMIT 1",
        )
        return all(
            self.conn.execute(q, (session_id, self.source_type)).fetchone() is not None
            for q in checks
        )

    def delete_insights(self, session_id: str) -> None:
        """Remove todos os insights de uma sessão (útil para reprocessamento)."""
        self.conn.execute("SAVEPOINT ai_write")
        try:
            for table in ("ai_summaries", "ai_topics", "ai_highlights"):
                self.conn.execute(
                    f"DELETE FROM {table} WHERE session_id = ? AND source_type=COALESCE(?,source_type)",  # noqa: S608
                    (session_id, self.source_type),
                )
            self.conn.execute("RELEASE ai_write")
        except Exception:
            self.conn.execute("ROLLBACK TO ai_write")
            self.conn.execute("RELEASE ai_write")
            raise
