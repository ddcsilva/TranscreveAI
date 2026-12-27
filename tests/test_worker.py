from unittest.mock import Mock

import pytest

from app.core.events import JobStatus
from app.database.connection import get_connection
from app.transcription.schemas import TranscriptionParams
from app.workers import qt_worker
from app.workers.job_queue import JobQueue


@pytest.mark.parametrize("expected", [JobStatus.CANCELLED, JobStatus.FAILED, JobStatus.COMPLETED])
def test_worker_persists_status(tmp_db_path, monkeypatch, sample_result, expected):
    queue = JobQueue()
    job = queue.submit(sample_result.media.path, TranscriptionParams())
    monkeypatch.setattr(qt_worker, "get_connection", lambda: get_connection(tmp_db_path))
    run = Mock(return_value=sample_result)
    monkeypatch.setattr(qt_worker.OfflinePipeline, "run", run)
    if expected == JobStatus.CANCELLED:
        job.cancel()
    if expected == JobStatus.FAILED:
        run.side_effect = RuntimeError("falhou")
    worker = qt_worker.JobWorker(queue)
    worker._process_job(queue.pop())
    row = get_connection(tmp_db_path).execute("SELECT * FROM transcription_jobs").fetchone()
    assert job.status == expected == row["status"]
    assert row["finished_at"]
    assert not queue.cancel(job.id)
    if expected == JobStatus.CANCELLED:
        run.assert_not_called()
    else:
        assert row["started_at"]
    if expected == JobStatus.COMPLETED:
        assert row["language"] == "pt"
    if expected == JobStatus.FAILED:
        assert "falhou" in row["error"]
