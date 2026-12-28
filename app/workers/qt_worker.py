"""Worker Qt: roda jobs em QThread e emite signals tipados."""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal, Slot

from app.core.events import JobStatus, JobStatusEvent
from app.core.logging import get_logger
from app.database.connection import get_connection
from app.database.library import session_lock
from app.database.repositories import (
    JobRepository,
    MediaRepository,
    SegmentRepository,
)
from app.ffmpeg import FFmpegError
from app.transcription.pipeline import CancelledError, OfflinePipeline

from .job_queue import Job, JobQueue

log = get_logger(__name__)


def describe_error(exc: BaseException) -> str:
    """Mensagem para a pessoa. O rastro completo fica no log."""
    text = str(exc).strip()
    if "out of memory" in text.lower():
        return "Memória da GPU insuficiente. Use um modelo menor, reduza o lote ou escolha CPU."
    if isinstance(exc, FFmpegError) or type(exc) is RuntimeError:
        return text
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


class JobWorker(QObject):
    """Worker rodando em QThread dedicada. Processa jobs sequencialmente."""

    progress = Signal(object)  # ProgressEvent
    segment = Signal(object)  # SegmentEvent
    status_changed = Signal(object)  # JobStatusEvent
    finished = Signal()

    def __init__(self, queue: JobQueue, poll_timeout: float = 0.5) -> None:
        super().__init__()
        self._queue = queue
        self._stop = False
        self._poll_timeout = poll_timeout

    @Slot()
    def run(self) -> None:
        log.info("worker_started")
        try:
            while not self._stop:
                job = self._queue.pop(timeout=self._poll_timeout)
                if job is None:
                    continue
                self._process_job(job)
        finally:
            log.info("worker_stopped")
            self.finished.emit()

    @Slot()
    def stop(self) -> None:
        self._stop = True

    # ----- internals -----
    def _process_job(self, job: Job) -> None:
        log.info("job_start", job_id=job.id)
        conn = None
        repo = None
        registered = False
        lock = None
        try:
            conn = get_connection()
            # A trava diferencia uma tarefa ativa de outra interrompida por queda.
            lock = session_lock(conn, job.id)
            if lock is None:
                raise RuntimeError("Biblioteca em uso ou sem permissão de escrita.")
            repo = JobRepository(conn)
            media = MediaRepository(conn)
            media_id = media.ensure_path(str(job.media_path))
            repo.create(job.id, media_id, job.params)
            registered = True
            if job.is_cancelled():
                raise CancelledError
            repo.set_status(job.id, JobStatus.RUNNING)
            self._emit_status(job, JobStatus.RUNNING)
            result = OfflinePipeline(job.params).run(
                job.id,
                job.media_path,
                on_progress=self.progress.emit,
                on_segment=self.segment.emit,
                is_cancelled=job.is_cancelled,
            )
            media.upsert(result.media)
            SegmentRepository(conn).save_result(job.id, result)
            repo.set_status(job.id, JobStatus.COMPLETED)
            self._emit_status(job, JobStatus.COMPLETED)
            log.info("job_done", job_id=job.id, n_segments=len(result.segments))
        except Exception as exc:
            if isinstance(exc, CancelledError):
                status, error = JobStatus.CANCELLED, None
            else:
                status, error = JobStatus.FAILED, describe_error(exc)
                log.exception("job_failed", job_id=job.id)
            if registered and repo:
                try:
                    repo.set_status(job.id, status, error=error)
                except Exception:
                    log.exception("job_status_failed", job_id=job.id)
            self._emit_status(job, status, error=error)
        finally:
            if lock is not None:
                lock.unlock()
            if conn is not None:
                conn.close()

    def _emit_status(self, job: Job, status: JobStatus, error: str | None = None) -> None:
        job.status = status
        job.error = error
        self.status_changed.emit(JobStatusEvent(job_id=job.id, status=status, error=error))


def start_worker_thread(queue: JobQueue) -> tuple[QThread, JobWorker]:
    """Cria QThread + JobWorker e inicia. Retorna (thread, worker) para o caller gerenciar."""
    thread = QThread()
    worker = JobWorker(queue)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    # Nota: NAO conectamos deleteLater aqui — o MainWindow gerencia o ciclo de vida
    # para evitar que o QThread seja destruido enquanto ainda esta rodando.
    thread.start()
    return thread, worker
