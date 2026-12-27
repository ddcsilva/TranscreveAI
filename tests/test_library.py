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
