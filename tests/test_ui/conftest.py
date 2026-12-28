import time
from contextlib import closing

import numpy as np
import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from app.core import config
from app.core.events import SegmentEvent
from app.database.connection import get_connection
from app.database.library import Recorder
from app.database.realtime_repo import RealtimeRepository


def wait_for(condition, timeout=5):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(15)
        time.sleep(0.005)
    assert condition()


@pytest.fixture()
def data(monkeypatch, tmp_path):
    """Biblioteca temporária. Um diálogo não previsto falha em vez de travar o teste."""
    app = QApplication.instance() or QApplication([])
    settings = config.Settings(_env_file=None, data_dir=tmp_path, model="turbo")
    settings.ensure_dirs()
    monkeypatch.setattr(config, "_settings", settings)
    monkeypatch.chdir(tmp_path)

    def unexpected(*args, **_):
        raise AssertionError(f"Diálogo inesperado: {args[1:3]}")

    for name in ("question", "warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, name, unexpected)
    with closing(get_connection()) as conn:
        yield conn
    app.processEvents()


@pytest.fixture()
def meeting(data):
    repo = RealtimeRepository(data)
    repo.start_session(
        "demo", profile="balanced", provider="local", model="small", language="pt", source="mix"
    )
    recorder = Recorder(data, "demo", ("mic", "loopback"))
    recorder.write({"mic": np.ones(16000) * 0.25, "loopback": np.ones(16000) * 0.75})
    recorder.close()
    repo.append_event("demo", SegmentEvent("demo", 0, 0, 0.5, "Reunião", is_final=True))
    repo.append_event("demo", SegmentEvent("demo", 1, 0.5, 1, "quinta", is_final=True))
    repo.finish_session("demo")
    data.execute("""INSERT INTO ai_summaries(id,session_id,source_type,summary_type,content,model_used)
                    VALUES('a','demo','realtime','final','quinta','local')""")
    return data


def add_file(conn, sid, path, texts=("bom dia", "até logo"), status="completed", error=None):
    from app.database.repositories import JobRepository, MediaRepository, SegmentRepository
    from app.transcription.schemas import (
        MediaInfo,
        Segment,
        TranscriptionParams,
        TranscriptionResult,
    )

    media = MediaInfo(path=str(path), duration_sec=10)
    params = TranscriptionParams()
    JobRepository(conn).create(sid, MediaRepository(conn).upsert(media), params)
    segments = [Segment(index=i, start=i, end=i + 1, text=t) for i, t in enumerate(texts)]
    SegmentRepository(conn).save_result(
        sid, TranscriptionResult(media=media, params=params, segments=segments)
    )
    conn.execute("UPDATE transcription_jobs SET status=?,error=? WHERE id=?", (status, error, sid))
