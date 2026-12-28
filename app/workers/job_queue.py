"""Fila de jobs em memoria com cancelamento por token."""

from __future__ import annotations

import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from app.core.events import JobStatus
from app.transcription.schemas import TranscriptionParams


@dataclass
class Job:
    id: str
    media_path: Path
    params: TranscriptionParams
    status: JobStatus = JobStatus.PENDING
    cancel_event: threading.Event = field(default_factory=threading.Event)
    error: str | None = None

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def cancel(self) -> None:
        self.cancel_event.set()


class JobQueue:
    """Fila FIFO thread-safe. Workers consomem com ``pop()``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: deque[Job] = deque()
        self._index: dict[str, Job] = {}
        self._not_empty = threading.Condition(self._lock)
        self._closed = False

    def submit(
        self, media_path: Path | str, params: TranscriptionParams, job_id: str | None = None
    ) -> Job:
        job = Job(
            id=job_id or uuid.uuid4().hex,
            media_path=Path(media_path),
            params=params,
        )
        with self._not_empty:
            if self._closed:
                raise RuntimeError("Fila encerrada")
            if job.id in self._index:
                raise ValueError("Identificador de job repetido")
            self._items.append(job)
            self._index[job.id] = job
            self._not_empty.notify()
        return job

    def pop(self, timeout: float | None = None) -> Job | None:
        with self._not_empty:
            self._not_empty.wait_for(lambda: self._closed or self._items, timeout)
            if not self._items:
                return None
            return self._items.popleft()

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._index.get(job_id)

    def all(self) -> list[Job]:
        with self._lock:
            return list(self._index.values())

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self._index.get(job_id)
            if job is None or job.status not in (JobStatus.PENDING, JobStatus.RUNNING):
                return False
            job.cancel()
            return True

    def discard(self, job_id: str) -> bool:
        """Retira da fila uma tarefa que ainda não começou. Ela não chega ao histórico."""
        with self._lock:
            job = self._index.get(job_id)
            if job is None or job not in self._items:
                return False
            job.cancel()
            self._items.remove(job)
            del self._index[job_id]
            return True

    def close(self) -> None:
        with self._not_empty:
            self._closed = True
            self._not_empty.notify_all()
