"""Worker Qt: roda jobs em QThread e emite signals tipados."""
from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal, Slot

from app.core.events import JobStatus, JobStatusEvent, ProgressEvent, SegmentEvent
from app.core.logging import get_logger
from app.database.connection import get_connection
from app.database.repositories import (
    ExportRepository,
    JobRepository,
    MediaRepository,
    SegmentRepository,
)
from app.transcription.pipeline import CancelledError, OfflinePipeline

from .job_queue import Job, JobQueue

log = get_logger(__name__)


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
        log.info("job_start", job_id=job.id, path=str(job.media_path))
        conn = get_connection()
        media_repo = MediaRepository(conn)
        job_repo = JobRepository(conn)
        seg_repo = SegmentRepository(conn)

        self._emit_status(job, JobStatus.RUNNING)

        try:
            pipeline = OfflinePipeline(job.params)
            result = pipeline.run(
                job.id,
                job.media_path,
                on_progress=lambda ev: self.progress.emit(ev),
                on_segment=lambda ev: self.segment.emit(ev),
                is_cancelled=job.is_cancelled,
            )

            # Persistencia
            media_id = media_repo.upsert(result.media)
            try:
                job_repo.create(job.id, media_id, job.params)
            except Exception:  # job ja existia
                pass
            seg_repo.save_result(job.id, result)
            job_repo.set_status(job.id, JobStatus.COMPLETED)
            job.status = JobStatus.COMPLETED
            self._emit_status(job, JobStatus.COMPLETED)
            log.info("job_done", job_id=job.id, n_segments=len(result.segments))
        except CancelledError:
            job_repo.set_status(job.id, JobStatus.CANCELLED)
            job.status = JobStatus.CANCELLED
            self._emit_status(job, JobStatus.CANCELLED)
            log.warning("job_cancelled", job_id=job.id)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
            log.exception("job_failed", job_id=job.id)
            job_repo.set_status(job.id, JobStatus.FAILED, error=err)
            job.status = JobStatus.FAILED
            job.error = err
            self._emit_status(job, JobStatus.FAILED, error=err)

    def _emit_status(
        self, job: Job, status: JobStatus, error: str | None = None
    ) -> None:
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
