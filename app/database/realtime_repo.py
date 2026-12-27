"""Repositorio leve para sessoes realtime."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from app.core.events import SegmentEvent


class RealtimeRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @property
    def connection(self):
        return self._conn

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    def start_session(
        self,
        session_id: str,
        *,
        profile: str,
        provider: str,
        model: str | None,
        language: str | None,
        source: str | None,
    ) -> None:
        self._conn.execute(
            """INSERT INTO realtime_sessions
               (id, profile, provider, model, language, source, started_at, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'running')""",
            (session_id, profile, provider, model, language, source, self._now()),
        )

    def finish_session(
        self, session_id: str, status: str = "finished", *, finished_at: str | None = None
    ) -> None:
        self._conn.execute(
            """UPDATE realtime_sessions
               SET finished_at = ?, status = ?
               WHERE id = ?""",
            (finished_at or self._now(), status, session_id),
        )

    def append_event(self, session_id: str, ev: SegmentEvent) -> None:
        self._conn.execute(
            """INSERT INTO realtime_events
               (session_id, seg_index, revision, start_sec, end_sec, text,
                is_partial, is_final, speaker, confidence)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id,
                ev.index,
                ev.revision,
                ev.start,
                ev.end,
                ev.text,
                int(ev.is_partial),
                int(ev.is_final),
                ev.speaker,
                ev.confidence,
            ),
        )

    def session_finals(self, session_id: str) -> list[dict]:
        rows = self._conn.execute(
            """SELECT seg_index, revision AS rev, start_sec, end_sec, text
               FROM realtime_events ev
               WHERE session_id = ? AND is_final = 1 AND id=(
                 SELECT e.id FROM realtime_events e WHERE e.session_id=ev.session_id
                 AND e.seg_index=ev.seg_index AND e.is_final=1 ORDER BY e.revision DESC,e.id DESC LIMIT 1
               )
               ORDER BY seg_index""",
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]
