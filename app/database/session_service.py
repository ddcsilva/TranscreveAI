"""Serviço unificado de consulta a sessões (batch + realtime) com busca FTS5."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel

from app.core.logging import get_logger
from app.database.connection import get_connection
from app.database.library import Preferences, enqueue_removal, retry_deletions, tracks
from app.database.reviews import read_revision, save_revision
from app.exports import export as _export
from app.transcription.schemas import (
    MediaInfo,
    Segment,
    TranscriptionParams,
    TranscriptionResult,
    Word,
)

log = get_logger(__name__)


# ── Modelos de domínio ────────────────────────────────────────────────────────


class SessionRow(BaseModel):
    source_type: str  # 'batch' | 'realtime'
    source_id: str
    title: str  # caminho de mídia (batch) ou perfil (realtime)
    provider: str | None
    language: str | None
    duration_sec: float | None
    started_at: str | None
    finished_at: str | None
    status: str
    error: str | None = None


class SegmentSummary(BaseModel):
    idx: int
    start_sec: float
    end_sec: float
    text: str
    speaker: str | None = None


class SessionDetail(BaseModel):
    row: SessionRow
    segments: list[SegmentSummary]
    revision: int = 0
    audio_count: int = 0
    protected: bool = False
    expires: str = ""


# ── Helpers SQL ───────────────────────────────────────────────────────────────


_MAX_TERMS = 8


def fold(text: str) -> str:
    """Minúsculas sem acento, como o índice de texto do SQLite."""
    if text.isascii():
        return text.lower()
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _search_terms(search: str) -> list[tuple[str, str]]:
    """Separa a consulta em pares (expressão FTS5, texto para o nome do arquivo).

    Cada palavra vale também como começo de palavra. Aspas procuram a sequência exata.
    """
    terms = []
    for phrase, loose in re.findall(r'"([^"]+)"|([^\s"]+)', search):
        words = re.findall(r"[^\W_]+", phrase or loose)
        if words:
            text = " ".join(words)
            terms.append((f'"{text}"' + ("" if phrase else "*"), fold(phrase or loose)))
    return terms[:_MAX_TERMS]


def _file_name(path: str) -> str:
    return fold(Path(path).name)


_SELECT_BATCH = """\
SELECT
    'batch'      AS source_type,
    j.id         AS source_id,
    m.path       AS title,
    j.model      AS provider,
    j.language,
    m.duration_sec,
    COALESCE(j.started_at, j.created_at) AS started_at,
    j.finished_at,
    j.status,
    j.error
FROM transcription_jobs j
JOIN media_files m ON j.media_file_id = m.id
"""

_SELECT_REALTIME = """\
SELECT
    'realtime'   AS source_type,
    s.id         AS source_id,
    s.profile    AS title,
    s.provider,
    s.language,
    CASE
        WHEN EXISTS (SELECT 1 FROM recording_tracks t WHERE t.session_id=s.id AND t.frames>0)
        THEN (SELECT max(t.frames) FROM recording_tracks t WHERE t.session_id=s.id)/16000.0
        WHEN s.finished_at IS NOT NULL AND s.started_at IS NOT NULL
        THEN (julianday(s.finished_at) - julianday(s.started_at)) * 86400.0
        ELSE NULL
    END          AS duration_sec,
    s.started_at,
    s.finished_at,
    s.status,
    NULL         AS error
FROM realtime_sessions s
"""

# Um termo por condição: as palavras podem estar em falas diferentes da mesma sessão.
_BATCH_MATCH = """(instr(file_name(m.path), ?) > 0 OR j.id IN (
    SELECT seg.job_id FROM segments seg
    WHERE seg.id IN (SELECT rowid FROM segments_fts WHERE segments_fts MATCH ?)
    AND NOT EXISTS(SELECT 1 FROM review_versions v WHERE v.source_type='batch' AND v.source_id=seg.job_id)
    UNION SELECT source_id FROM review_fts WHERE source_type='batch' AND review_fts MATCH ?
))
"""

_RT_MATCH = """s.id IN (
    SELECT ev.session_id FROM realtime_events ev
    WHERE ev.id IN (SELECT rowid FROM realtime_events_fts WHERE realtime_events_fts MATCH ?)
    AND ev.is_final=1 AND ev.id=(
        SELECT e.id FROM realtime_events e WHERE e.session_id=ev.session_id AND e.seg_index=ev.seg_index
        AND e.is_final=1 ORDER BY e.revision DESC,e.id DESC LIMIT 1)
    AND NOT EXISTS(SELECT 1 FROM review_versions v WHERE v.source_type='realtime' AND v.source_id=ev.session_id)
    UNION SELECT source_id FROM review_fts WHERE source_type='realtime' AND review_fts MATCH ?
)
"""

# Há datas ISO com fuso e datas do SQLite sem ele. Como texto, a ordem sairia errada.
_ORDER_LIMIT = "ORDER BY julianday(started_at) DESC, started_at DESC LIMIT ? OFFSET ?"


# ── Serviço ───────────────────────────────────────────────────────────────────


class SessionService:
    """Consulta unificada de sessões batch e realtime com suporte a FTS5.

    Deve ser instanciado e chamado exclusivamente em worker threads —
    nunca na thread principal do Qt.
    """

    def __init__(self, db_path: Path | None = None) -> None:
        self._conn: sqlite3.Connection = get_connection(db_path)
        self._conn.create_function("file_name", 1, _file_name, deterministic=True)

    # ── API pública ───────────────────────────────────────────────────────

    def list_sessions(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        search: str | None = None,
        kind: str | None = None,
    ) -> list[SessionRow]:
        """*kind* limita a ``batch`` (arquivos) ou ``realtime`` (gravações)."""
        log.debug(
            "session_service.list_sessions",
            has_search=bool(search),
            limit=limit,
            offset=offset,
        )
        rows = self._query_sessions(search=search, limit=limit, offset=offset, kind=kind)
        return [SessionRow(**dict(r)) for r in rows]

    def get_session_detail(
        self, source_type: str, source_id: str, revision: int | None = None
    ) -> SessionDetail:
        log.debug(
            "session_service.get_detail",
            source_type=source_type,
            source_id=source_id,
        )
        row = self._get_row(source_type, source_id)
        segments = self._get_segments(source_type, source_id)
        version = read_revision(self._conn, source_type, source_id, revision)
        for seg in segments:
            if seg.idx in version.changes:
                seg.text, seg.speaker = version.changes[seg.idx]
        detail = SessionDetail(row=row, segments=segments, revision=version.number)
        if source_type == "realtime":
            files = tracks(self._conn, source_id)
            detail.audio_count = len(files)
            detail.protected = any(t["protected"] for t in files)
            days = Preferences.load(self._conn).keep_days
            if (
                files
                and not detail.protected
                and days
                and row.finished_at
                and row.status in ("finished", "partial")
            ):
                end = datetime.fromisoformat(row.finished_at)
                if not end.tzinfo:
                    end = end.replace(tzinfo=UTC)
                detail.expires = (
                    (end + timedelta(days=days)).astimezone().strftime("%d/%m/%Y %H:%M")
                )
        return detail

    def pending_removals(self):
        return self._conn.execute("SELECT count(*) FROM pending_deletions").fetchone()[0]

    def versions(self, kind, sid):
        rows = self._conn.execute(
            "SELECT revision,created_at FROM review_versions WHERE source_type=? AND source_id=? ORDER BY revision DESC",
            (kind, sid),
        )
        return [(r[0], r[1]) for r in rows] + [(0, "Original")]

    def save_edits(self, kind, sid, edits, expected, limit=20, *, restore=None):
        with self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            row = self._get_row(kind, sid)
            if row.status not in ("completed", "finished", "partial", "failed"):
                raise ValueError("Aguarde o fim da sessão antes de editar.")
            base = self._get_segments(kind, sid)
            if restore is None:
                changes = read_revision(self._conn, kind, sid).changes
                for idx, (text, speaker) in edits.items():
                    changes[idx] = (text.strip(), speaker.strip() or None if speaker else None)
            else:
                changes = read_revision(self._conn, kind, sid, restore).changes
            return save_revision(self._conn, kind, sid, base, changes, expected, limit)

    def delete_session(self, source_type: str, source_id: str) -> None:
        """Remove permanentemente uma sessão e todos os seus dados associados."""
        if source_type not in {"batch", "realtime"}:
            raise ValueError("Tipo de sessão inválido")
        with self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if source_type == "realtime":
                if self._conn.execute(
                    "SELECT 1 FROM realtime_sessions WHERE id=? AND status='running'", (source_id,)
                ).fetchone():
                    raise ValueError("Encerre a captura antes de excluir.")
                enqueue_removal(self._conn, source_id)
            self._delete_session(source_type, source_id)
        if source_type == "realtime":
            retry_deletions(self._conn)

    def _delete_session(self, source_type: str, source_id: str) -> None:
        log.info(
            "session_service.delete",
            source_type=source_type,
            source_id=source_id,
        )
        if source_type == "batch":
            row = self._conn.execute(
                "SELECT media_file_id FROM transcription_jobs WHERE id = ?",
                (source_id,),
            ).fetchone()
            media_id: int | None = row["media_file_id"] if row else None
            # Limpa provider_runs (sem FK CASCADE)
            self._conn.execute("DELETE FROM provider_runs WHERE job_id = ?", (source_id,))
            # Apaga job — CASCADE apaga segments, words, speakers, exports
            # (os triggers FTS5 disparam automaticamente para cada segmento)
            self._conn.execute("DELETE FROM transcription_jobs WHERE id = ?", (source_id,))
            # Apaga media_file se nenhum outro job referenciar
            if media_id is not None:
                remaining = self._conn.execute(
                    "SELECT COUNT(*) AS c FROM transcription_jobs WHERE media_file_id = ?",
                    (media_id,),
                ).fetchone()["c"]
                if remaining == 0:
                    self._conn.execute("DELETE FROM media_files WHERE id = ?", (media_id,))
        else:
            self._conn.execute("DELETE FROM provider_runs WHERE session_id = ?", (source_id,))
            # CASCADE apaga realtime_events (triggers FTS5 disparam)
            self._conn.execute("DELETE FROM realtime_sessions WHERE id = ?", (source_id,))
        for table in ("review_versions", "review_fts", "analysis_state"):
            self._conn.execute(
                f"DELETE FROM {table} WHERE source_type=? AND source_id=?", (source_type, source_id)
            )
        for table in ("ai_summaries", "ai_topics", "ai_highlights"):
            self._conn.execute(
                f"DELETE FROM {table} WHERE source_type = ? AND session_id = ?",
                (source_type, source_id),
            )
        # Remove summary/embedding scaffold se existir
        self._conn.execute(
            "DELETE FROM session_summaries WHERE source_type = ? AND source_id = ?",
            (source_type, source_id),
        )
        log.info(
            "session_service.delete.done",
            source_type=source_type,
            source_id=source_id,
        )

    def reexport(self, source_type: str, source_id: str, fmt: str, dest_path: Path) -> Path:
        log.info(
            "session_service.reexport",
            source_type=source_type,
            source_id=source_id,
            fmt=fmt,
            dest=str(dest_path),
        )
        result = self.build_result(source_type, source_id)
        output = _export(result, fmt, dest_path)
        log.info("session_service.reexport.done", path=str(output))
        return output

    # ── Internos ─────────────────────────────────────────────────────────

    def _query_sessions(
        self,
        *,
        search: str | None,
        limit: int,
        offset: int,
        kind: str | None = None,
    ) -> list[sqlite3.Row]:
        terms = _search_terms(search or "")
        queries: list[str] = []
        params: list[str | int] = []
        if kind != "realtime":
            where = " AND ".join([_BATCH_MATCH] * len(terms))
            queries.append(_SELECT_BATCH + (f"WHERE {where}" if terms else ""))
            for match, name in terms:
                params += [name, match, match]
        if kind != "batch":
            where = " AND ".join([_RT_MATCH] * len(terms))
            queries.append(_SELECT_REALTIME + (f"WHERE {where}" if terms else ""))
            for match, _ in terms:
                params += [match, match]
        sql = f"SELECT * FROM ({' UNION ALL '.join(queries)}) {_ORDER_LIMIT}"
        return self._conn.execute(sql, [*params, limit, offset]).fetchall()

    def _get_row(self, source_type: str, source_id: str) -> SessionRow:
        if source_type not in ("batch", "realtime"):
            raise ValueError("Tipo de sessão inválido.")
        if source_type == "batch":
            sql = _SELECT_BATCH + "WHERE j.id = ?"
        else:
            sql = _SELECT_REALTIME + "WHERE s.id = ?"
        row = self._conn.execute(sql, (source_id,)).fetchone()
        if row is None:
            raise ValueError(f"Sessão não encontrada: {source_type}/{source_id}")
        return SessionRow(**dict(row))

    def _get_segments(self, source_type: str, source_id: str) -> list[SegmentSummary]:
        if source_type == "batch":
            cur = self._conn.execute(
                "SELECT idx, start_sec, end_sec, text, speaker"
                " FROM segments WHERE job_id = ? ORDER BY idx",
                (source_id,),
            )
        else:
            # Retorna apenas eventos finais com a maior revisão por seg_index
            cur = self._conn.execute(
                """SELECT e.seg_index AS idx, e.start_sec, e.end_sec, e.text, e.speaker
                   FROM realtime_events e
                   WHERE e.session_id = ?
                     AND e.is_final = 1
                     AND e.id = (
                         SELECT e2.id FROM realtime_events e2
                         WHERE e2.session_id = e.session_id
                           AND e2.seg_index = e.seg_index
                           AND e2.is_final = 1 ORDER BY e2.revision DESC, e2.id DESC LIMIT 1
                     )
                   ORDER BY e.seg_index""",
                (source_id,),
            )
        return [
            SegmentSummary(
                idx=r["idx"],
                start_sec=r["start_sec"],
                end_sec=r["end_sec"],
                text=r["text"],
                speaker=r["speaker"],
            )
            for r in cur.fetchall()
        ]

    def build_result(self, source_type: str, source_id: str) -> TranscriptionResult:
        """Recompõe o mesmo resultado para a fila, a captura e o histórico."""
        row = self._get_row(source_type, source_id)
        if source_type == "batch":
            result = self._batch_result(row)
            version = read_revision(self._conn, source_type, source_id)
            for seg in result.segments:
                if seg.index in version.changes:
                    text, speaker = version.changes[seg.index]
                    if text != seg.text:
                        seg.words = []
                    else:
                        for word in seg.words:
                            word.speaker = speaker
                    seg.text, seg.speaker = text, speaker
            if version.number:
                result.speakers = sorted({s.speaker for s in result.segments if s.speaker})
            return result

        segments = [
            Segment(index=s.idx, start=s.start_sec, end=s.end_sec, text=s.text, speaker=s.speaker)
            for s in self.get_session_detail(source_type, source_id).segments
        ]
        duration = row.duration_sec or max((s.end for s in segments), default=0.0)
        model = self._conn.execute(
            "SELECT model FROM realtime_sessions WHERE id = ?", (source_id,)
        ).fetchone()["model"]
        return TranscriptionResult(
            media=MediaInfo(path=source_id, duration_sec=duration),
            params=TranscriptionParams(model=model or row.provider or "realtime"),
            language=row.language,
            duration_sec=duration,
            segments=segments,
            speakers=sorted({s.speaker for s in segments if s.speaker}),
        )

    def _batch_result(self, row: SessionRow) -> TranscriptionResult:
        words: dict[int, list[Word]] = {}
        for item in self._conn.execute(
            """SELECT w.segment_id, w.start_sec AS start, w.end_sec AS end,
                      w.text, w.probability, w.speaker
               FROM words w JOIN segments s ON s.id = w.segment_id
               WHERE s.job_id = ? ORDER BY w.id""",
            (row.source_id,),
        ):
            words.setdefault(item["segment_id"], []).append(Word(**dict(item)))

        segments = [
            Segment(**dict(item), words=words.get(item["id"], []))
            for item in self._conn.execute(
                """SELECT id, idx AS 'index', start_sec AS start, end_sec AS end,
                          text, speaker, avg_logprob, no_speech_prob
                   FROM segments WHERE job_id = ? ORDER BY idx""",
                (row.source_id,),
            )
        ]
        metadata = self._conn.execute(
            "SELECT payload FROM result_metadata WHERE job_id = ?", (row.source_id,)
        ).fetchone()
        if metadata:
            result = TranscriptionResult.model_validate_json(metadata["payload"])
            result.segments = segments
            return result

        # Registros anteriores à versão 5 não possuem metadados completos.
        job = self._conn.execute(
            "SELECT * FROM transcription_jobs WHERE id = ?", (row.source_id,)
        ).fetchone()
        return TranscriptionResult(
            media=MediaInfo(path=row.title, duration_sec=row.duration_sec),
            params=TranscriptionParams(**dict(job)),
            language=row.language,
            duration_sec=row.duration_sec,
            segments=segments,
            speakers=sorted({s.speaker for s in segments if s.speaker}),
        )

    def close(self) -> None:
        self._conn.close()
