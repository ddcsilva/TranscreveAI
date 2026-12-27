"""Fila de jobs semânticos (sumarização, extração de tópicos/highlights)."""

from __future__ import annotations

import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

from app.chunking.chunker import SemanticChunk
from app.core.events import JobStatus


@dataclass
class SemanticJob:
    """Unidade de trabalho para o pipeline semântico.

    Campos
    ------
    id:
        Identificador único gerado automaticamente.
    session_id:
        ID da sessão batch (``transcription_jobs.id``) ou realtime
        (``realtime_sessions.id``) a que pertence.
    source_type:
        Origem: ``"batch"`` ou ``"realtime"``.
    chunks:
        Chunks semânticos produzidos pelo ``SemanticChunker``.
    status:
        Estado atual do job (``PENDING → RUNNING → COMPLETED | FAILED | CANCELLED``).
    cancel_event:
        Sinaliza cancelamento; verificado pelo pipeline entre estágios.
    error:
        Mensagem de erro preenchida em caso de falha.
    progress:
        Progresso 0.0–1.0 atualizado pelo pipeline conforme avança.
    """

    id: str
    session_id: str
    source_type: Literal["batch", "realtime"]
    chunks: list[SemanticChunk]
    status: JobStatus = JobStatus.PENDING
    cancel_event: threading.Event = field(default_factory=threading.Event)
    error: str | None = None
    progress: float = 0.0

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def cancel(self) -> None:
        self.cancel_event.set()


class SemanticJobQueue:
    """Fila FIFO thread-safe para jobs semânticos.

    Paralela à ``JobQueue`` de transcrição — não herda nem depende dela.
    Múltiplos consumers (workers) podem chamar ``pop()`` com bloqueio.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: deque[SemanticJob] = deque()
        self._index: dict[str, SemanticJob] = {}
        self._not_empty = threading.Condition(self._lock)
        self._closed = False

    def submit(
        self,
        session_id: str,
        source_type: Literal["batch", "realtime"],
        chunks: list[SemanticChunk],
        *,
        job_id: str | None = None,
    ) -> SemanticJob:
        """Cria e enfileira um novo SemanticJob."""
        job = SemanticJob(
            id=job_id or uuid.uuid4().hex,
            session_id=session_id,
            source_type=source_type,
            chunks=chunks,
        )
        with self._not_empty:
            if self._closed:
                raise RuntimeError("SemanticJobQueue já foi fechada")
            self._items.append(job)
            self._index[job.id] = job
            self._not_empty.notify()
        return job

    def pop(self, timeout: float | None = None) -> SemanticJob | None:
        """Remove e retorna o próximo job. Bloqueia até ``timeout`` segundos se vazia."""
        with self._not_empty:
            if not self._items:
                self._not_empty.wait(timeout=timeout)
            if not self._items:
                return None
            return self._items.popleft()

    def get(self, job_id: str) -> SemanticJob | None:
        """Retorna o job pelo id sem removê-lo da fila."""
        with self._lock:
            return self._index.get(job_id)

    def cancel(self, session_id: str) -> bool:
        """Cancela o primeiro job pendente com o session_id dado.

        Retorna True se encontrou e cancelou, False se não havia job pendente.
        """
        with self._lock:
            for job in self._items:
                if job.session_id == session_id and job.status == JobStatus.PENDING:
                    job.cancel()
                    return True
            # Também cancela jobs em execução (o pipeline verifica cancel_event)
            for job in self._index.values():
                if (
                    job.session_id == session_id
                    and job.status == JobStatus.RUNNING
                    and not job.is_cancelled()
                ):
                    job.cancel()
                    return True
        return False

    def close(self) -> None:
        """Fecha a fila e desbloqueia consumidores em espera."""
        with self._not_empty:
            self._closed = True
            self._not_empty.notify_all()
