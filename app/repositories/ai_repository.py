"""Repositório CRUD para dados da camada AI (summaries, topics, highlights)."""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Literal

from app.ai_pipeline.pipeline import SummarizationResult
from app.semantic.highlight_extractor import Highlight
from app.semantic.topic_extractor import Topic


class AIRepository:
    """Persiste e recupera dados produzidos pela Semantic Intelligence Layer.

    Segue o padrão ``__init__(conn: sqlite3.Connection)`` dos demais repositórios.
    Todas as escritas são executadas em transação explícita com rollback automático.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # ── Summaries ─────────────────────────────────────────────────────────────

    def save_summaries(self, result: SummarizationResult) -> None:
        """Persiste chunk summaries + final summary de um SummarizationResult.

        Substitui registros anteriores da mesma sessão/source_type (idempotente).
        Usa ``executemany`` para inserir todos os chunks em uma única transação.
        """
        now = datetime.now(timezone.utc).isoformat()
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
        self.conn.execute("BEGIN")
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
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def get_final_summary(self, session_id: str) -> str | None:
        """Retorna o texto do resumo final de uma sessão, ou ``None`` se não existir."""
        cur = self.conn.execute(
            "SELECT content FROM ai_summaries WHERE session_id = ? AND summary_type = 'final'",
            (session_id,),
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
                "SELECT * FROM ai_summaries WHERE session_id = ? AND summary_type = ?"
                " ORDER BY created_at",
                (session_id, summary_type),
            )
        else:
            cur = self.conn.execute(
                "SELECT * FROM ai_summaries WHERE session_id = ? ORDER BY created_at",
                (session_id,),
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
        now = datetime.now(timezone.utc).isoformat()
        rows = [
            (uuid.uuid4().hex, session_id, source_type, t.topic, t.relevance, now)
            for t in topics
        ]
        self.conn.execute("BEGIN")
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
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def get_topics(self, session_id: str) -> list[sqlite3.Row]:
        """Retorna tópicos de uma sessão ordenados por relevância decrescente."""
        cur = self.conn.execute(
            "SELECT * FROM ai_topics WHERE session_id = ? ORDER BY relevance DESC",
            (session_id,),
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
        now = datetime.now(timezone.utc).isoformat()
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
        self.conn.execute("BEGIN")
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
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def get_highlights(self, session_id: str) -> list[sqlite3.Row]:
        """Retorna highlights de uma sessão ordenados por importância decrescente."""
        cur = self.conn.execute(
            "SELECT * FROM ai_highlights WHERE session_id = ? ORDER BY importance DESC",
            (session_id,),
        )
        return cur.fetchall()

    # ── Status ────────────────────────────────────────────────────────────────

    def insights_ready(self, session_id: str) -> bool:
        """Retorna True se a sessão tem resumo final, tópicos e highlights persistidos."""
        checks = (
            "SELECT 1 FROM ai_summaries WHERE session_id = ? AND summary_type = 'final' LIMIT 1",
            "SELECT 1 FROM ai_topics    WHERE session_id = ? LIMIT 1",
            "SELECT 1 FROM ai_highlights WHERE session_id = ? LIMIT 1",
        )
        return all(
            self.conn.execute(q, (session_id,)).fetchone() is not None for q in checks
        )

    def delete_insights(self, session_id: str) -> None:
        """Remove todos os insights de uma sessão (útil para reprocessamento)."""
        self.conn.execute("BEGIN")
        try:
            for table in ("ai_summaries", "ai_topics", "ai_highlights"):
                self.conn.execute(
                    f"DELETE FROM {table} WHERE session_id = ?",  # noqa: S608
                    (session_id,),
                )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
