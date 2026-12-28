from __future__ import annotations

import time
from pathlib import Path

from app.core.events import JobStatus
from app.transcription.schemas import TranscriptionParams
from app.workers.job_queue import JobQueue


def test_submit_and_pop_fifo(tmp_path: Path) -> None:
    q = JobQueue()
    p = TranscriptionParams(model="small", device="cpu", compute_type="int8")
    j1 = q.submit(tmp_path / "a.wav", p)
    j2 = q.submit(tmp_path / "b.wav", p)
    assert q.pop().id == j1.id
    assert q.pop().id == j2.id


def test_pop_timeout_returns_none() -> None:
    q = JobQueue()
    start = time.time()
    assert q.pop(timeout=0.1) is None
    assert time.time() - start < 0.5


def test_cancel_sets_event(tmp_path: Path) -> None:
    q = JobQueue()
    p = TranscriptionParams(model="small", device="cpu", compute_type="int8")
    job = q.submit(tmp_path / "x.wav", p)
    assert not job.is_cancelled()
    assert q.cancel(job.id) is True
    assert job.is_cancelled()
    assert q.cancel("nao-existe") is False


def test_get_and_all(tmp_path: Path) -> None:
    q = JobQueue()
    p = TranscriptionParams(model="small", device="cpu", compute_type="int8")
    j = q.submit(tmp_path / "x.wav", p)
    assert q.get(j.id) is j
    assert len(q.all()) == 1
    assert j.status == JobStatus.PENDING


def test_closed_queue_and_duplicate_ids():
    import pytest

    q = JobQueue()
    params = TranscriptionParams()
    q.submit("a.wav", params, "one")
    with pytest.raises(ValueError):
        q.submit("b.wav", params, "one")
    q.close()
    assert q.pop().id == "one"
    assert q.pop() is None
    with pytest.raises(RuntimeError):
        q.submit("c.wav", params)


def test_discard_only_removes_what_has_not_started(tmp_path: Path) -> None:
    q = JobQueue()
    p = TranscriptionParams(model="small", device="cpu", compute_type="int8")
    running, waiting = (q.submit(tmp_path / name, p) for name in ("a.wav", "b.wav"))
    assert q.pop(timeout=0).id == running.id
    assert not q.discard(running.id) and not running.is_cancelled()
    assert q.discard(waiting.id) and waiting.is_cancelled()
    assert not q.discard(waiting.id)
    assert q.pop(timeout=0) is None and q.get(waiting.id) is None
