import wave
from contextlib import closing
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from app.core.events import SegmentEvent
from app.database.connection import get_connection
from app.database.library import (
    Preferences,
    Recorder,
    cleanup,
    media_paths,
    remove_audio,
    retry_deletions,
    tracks,
)
from app.database.realtime_repo import RealtimeRepository
from app.database.session_service import SessionService


@pytest.fixture()
def library(tmp_db_path, tmp_path):
    with closing(get_connection(tmp_db_path)) as conn:
        Preferences(str(tmp_path / "disk")).save(conn)
        yield conn


def record(conn, sid="meeting"):
    repo = RealtimeRepository(conn)
    repo.start_session(
        sid, profile="balanced", provider="local", model="small", language="pt", source="mix"
    )
    rec = Recorder(conn, sid, ("mic", "loopback"))
    for _ in range(3):
        rec.write({"mic": np.ones(1600) * 0.5, "loopback": np.zeros(1600)})
    assert rec.close()
    repo.append_event(sid, SegmentEvent(sid, 0, 0, 0.3, "teste", is_final=True))
    repo.finish_session(sid)
    return media_paths(conn, sid)


def test_audio_only_keeps_text_and_other_meetings(library, tmp_db_path):
    files = record(library)
    other = record(library, "other")
    extra = files["mic"].parent / "export.srt"
    extra.write_text("legenda")
    for file in files.values():
        with wave.open(str(file)) as wav:
            assert wav.getnframes() == 4800
    with closing(SessionService(tmp_db_path)) as service:
        service.save_edits("realtime", "meeting", {0: ("sexta", "Ana")}, 0)
        assert not remove_audio(library, "meeting")
        assert service.list_sessions(search="sexta")
        assert len(service.versions("realtime", "meeting")) == 2
    assert extra.exists() and not any(p.exists() for p in files.values())
    assert all(p.exists() for p in other.values())


def test_pending_removal_survives_restart(library, tmp_db_path, tmp_path):
    paths = record(library)
    old = tmp_path / "disk"
    Preferences(str(tmp_path / "new")).save(library)
    assert media_paths(library, "meeting") == paths
    old.rename(tmp_path / "offline")
    with closing(SessionService(tmp_db_path)) as service:
        service.delete_session("realtime", "meeting")
        assert service.list_sessions() == []
    with closing(get_connection(tmp_db_path)) as other:
        assert retry_deletions(other) == 2
        (tmp_path / "offline").rename(old)
        assert retry_deletions(other) == 0
    assert not any(p.exists() for p in paths.values())


def test_retention_opt_in_protection_and_replacement(library):
    files = record(library)
    later = datetime.now(UTC) + timedelta(days=31)
    assert cleanup(library, later) == 0
    assert len(tracks(library, "meeting")) == 2
    Preferences(keep_days=30).save(library)
    library.execute("UPDATE recording_tracks SET protected=1")
    cleanup(library, later)
    assert files["mic"].exists()
    library.execute("UPDATE recording_tracks SET protected=0")
    files["mic"].write_bytes(b"outro arquivo")
    assert cleanup(library, later) == 1
    assert files["mic"].read_bytes() == b"outro arquivo"
    assert not files["loopback"].exists()


def test_recovery_after_abrupt_exit_respects_live_capture(library, tmp_db_path):
    import subprocess
    import sys

    from app.database.library import recover_interrupted, session_lock

    script = """
import os,sys,numpy as np
from pathlib import Path
from app.database.connection import get_connection
from app.database.library import Recorder,session_lock
conn=get_connection(Path(sys.argv[1]))
lock=session_lock(conn,'abrupt')
assert lock
conn.execute("INSERT INTO realtime_sessions(id,profile,provider) VALUES('abrupt','balanced','local')")
r=Recorder(conn,'abrupt',('mic','loopback'))
for i in range(40):
    r.write({'mic':np.ones(1600),'loopback':np.zeros(1600)})
os._exit(0)
"""
    subprocess.run([sys.executable, "-c", script, str(tmp_db_path)], check=True, timeout=15)
    lock = session_lock(library, "active")
    assert lock is not None
    try:
        library.execute(
            "INSERT INTO realtime_sessions(id,profile,provider) VALUES('active','balanced','local')"
        )
        recover_interrupted(library)
        assert (
            library.execute("SELECT status FROM realtime_sessions WHERE id='active'").fetchone()[0]
            == "running"
        )
        assert (
            library.execute("SELECT status FROM realtime_sessions WHERE id='abrupt'").fetchone()[0]
            == "partial"
        )
        recovered = media_paths(library, "abrupt")
        assert len(recovered) == 2
        for file in recovered.values():
            with wave.open(str(file)) as audio:
                assert audio.getnframes() == 64000
        assert all(r["protected"] for r in tracks(library, "abrupt"))
    finally:
        lock.unlock()


def test_retry_after_only_one_track_was_removed(library, monkeypatch):
    from pathlib import Path

    paths = record(library)
    original = Path.unlink

    def fail_on_system(path, *args, **kwargs):
        if path == paths["loopback"]:
            raise PermissionError
        return original(path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", fail_on_system)
        assert remove_audio(library, "meeting") == 1
        assert not paths["mic"].exists()
    assert retry_deletions(library) == 0
    assert not paths["loopback"].exists()


def test_reconnect_after_disk_disappears_during_stop(library, tmp_path, monkeypatch):
    from app.database.library import recover_interrupted

    repo = RealtimeRepository(library)
    repo.start_session(
        "x", profile="balanced", model="small", language="pt", provider="local", source="mic"
    )
    recorder = Recorder(library, "x", ("mic",))
    recorder.write({"mic": np.zeros(1600)})
    root = tmp_path / "disk"
    offline = tmp_path / "removed"
    # O Windows não permite renomear uma pasta enquanto o WAV está aberto.
    # Desconectar logo depois do flush, antes da validação de identidade.
    close_files = recorder._stack.close

    def disconnect():
        close_files()
        root.rename(offline)

    monkeypatch.setattr(recorder._stack, "close", disconnect)
    assert not recorder.close()
    repo.finish_session("x", "partial")
    assert not media_paths(library, "x")
    offline.rename(root)
    recover_interrupted(library)
    assert media_paths(library, "x")["mic"].exists()
    assert tracks(library, "x")[0]["frames"] == 1600


def test_interrupted_file_job_can_be_recovered_and_deleted(library, tmp_db_path):
    from app.core.events import JobStatus
    from app.database.library import recover_interrupted, session_lock
    from app.database.repositories import JobRepository, MediaRepository
    from app.transcription.schemas import TranscriptionParams

    jobs = JobRepository(library)
    media = MediaRepository(library).ensure_path("/m/a.wav")
    for name in ("queda", "ativa"):
        jobs.create(name, media, TranscriptionParams())
        jobs.set_status(name, JobStatus.RUNNING)
    lock = session_lock(library, "ativa")
    try:
        recover_interrupted(library)
        with closing(SessionService(tmp_db_path)) as service:
            row = service._get_row("batch", "queda")
            assert row.status == "failed" and "interrompida" in row.error.lower()
            assert service._get_row("batch", "ativa").status == "running"
    finally:
        lock.unlock()
