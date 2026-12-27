"""Repositorios CRUD para midia, jobs, segmentos e exports."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.core.events import JobStatus
from app.transcription.schemas import MediaInfo, TranscriptionParams, TranscriptionResult


class MediaRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def ensure_path(self, path: str) -> int:
        """Registra o arquivo antes do processamento sem apagar metadados anteriores."""
        self.conn.execute("INSERT OR IGNORE INTO media_files(path) VALUES (?)", (path,))
        return self.conn.execute("SELECT id FROM media_files WHERE path = ?", (path,)).fetchone()[0]

    def upsert(self, media: MediaInfo) -> int:
        cur = self.conn.execute("SELECT id FROM media_files WHERE path = ?", (media.path,))
        row = cur.fetchone()
        if row is not None:
            self.conn.execute(
                """UPDATE media_files SET duration_sec = ?, sample_rate = ?, channels = ?,
                   codec = ?, size_bytes = ? WHERE id = ?""",
                (
                    media.duration_sec,
                    media.sample_rate,
                    media.channels,
                    media.codec,
                    media.size_bytes,
                    row["id"],
                ),
            )
            return int(row["id"])
        cur = self.conn.execute(
            """INSERT INTO media_files(path, duration_sec, sample_rate, channels, codec, size_bytes)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                media.path,
                media.duration_sec,
                media.sample_rate,
                media.channels,
                media.codec,
                media.size_bytes,
            ),
        )
        return int(cur.lastrowid or 0)


class JobRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def create(
        self,
        job_id: str,
        media_id: int,
        params: TranscriptionParams,
        status: JobStatus = JobStatus.PENDING,
    ) -> None:
        self.conn.execute(
            """INSERT INTO transcription_jobs
               (id, media_file_id, status, model, device, compute_type, language, diarize)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                job_id,
                media_id,
                status.value,
                params.model,
                params.device,
                params.compute_type,
                params.language,
                1 if params.diarize else 0,
            ),
        )

    def set_status(self, job_id: str, status: JobStatus, error: str | None = None) -> None:
        now = datetime.now(UTC).isoformat()
        if status == JobStatus.RUNNING:
            self.conn.execute(
                "UPDATE transcription_jobs SET status = ?, started_at = ? WHERE id = ?",
                (status.value, now, job_id),
            )
        elif status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
            self.conn.execute(
                "UPDATE transcription_jobs SET status = ?, finished_at = ?, error = ? WHERE id = ?",
                (status.value, now, error, job_id),
            )
        else:
            self.conn.execute(
                "UPDATE transcription_jobs SET status = ? WHERE id = ?",
                (status.value, job_id),
            )

    def list_recent(self, limit: int = 50) -> list[sqlite3.Row]:
        cur = self.conn.execute(
            """SELECT j.*, m.path AS media_path
               FROM transcription_jobs j
               JOIN media_files m ON j.media_file_id = m.id
               ORDER BY j.created_at DESC LIMIT ?""",
            (limit,),
        )
        return cur.fetchall()


class SegmentRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def save_result(self, job_id: str, result: TranscriptionResult) -> None:
        # Transacao explicita: limpa antigos e re-grava.
        self.conn.execute("BEGIN")
        try:
            self.conn.execute("DELETE FROM segments WHERE job_id = ?", (job_id,))
            self.conn.execute("DELETE FROM speakers WHERE job_id = ?", (job_id,))
            self.conn.execute(
                "INSERT OR REPLACE INTO result_metadata(job_id, payload) VALUES (?, ?)",
                (job_id, result.model_dump_json(exclude={"segments"})),
            )
            self.conn.execute(
                "UPDATE transcription_jobs SET language = COALESCE(?, language) WHERE id = ?",
                (result.language, job_id),
            )
            for seg in result.segments:
                cur = self.conn.execute(
                    """INSERT INTO segments
                       (job_id, idx, start_sec, end_sec, text, speaker, avg_logprob, no_speech_prob)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        job_id,
                        seg.index,
                        seg.start,
                        seg.end,
                        seg.text,
                        seg.speaker,
                        seg.avg_logprob,
                        seg.no_speech_prob,
                    ),
                )
                seg_id = int(cur.lastrowid or 0)
                for w in seg.words:
                    self.conn.execute(
                        """INSERT INTO words
                           (segment_id, start_sec, end_sec, text, probability, speaker)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (seg_id, w.start, w.end, w.text, w.probability, w.speaker),
                    )
            for spk in result.speakers:
                self.conn.execute(
                    "INSERT OR IGNORE INTO speakers(job_id, speaker_id) VALUES (?, ?)",
                    (job_id, spk),
                )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise


class ExportRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def record(self, job_id: str, fmt: str, path: Path | str) -> None:
        self.conn.execute(
            "INSERT INTO exports(job_id, format, path) VALUES (?, ?, ?)",
            (job_id, fmt, str(path)),
        )
