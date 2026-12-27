from pathlib import Path

from app.core.events import SegmentEvent
from app.database.connection import get_connection
from app.database.realtime_repo import RealtimeRepository


def test_session_and_events_roundtrip(tmp_db_path: Path):
    conn = get_connection(tmp_db_path)
    repo = RealtimeRepository(conn)
    repo.start_session(
        "sid1",
        profile="balanced",
        provider="local",
        model="distil-large-v3",
        language="pt",
        source="mic",
    )
    for i, (text, final) in enumerate([("a", False), ("abc", True), ("x", True)]):
        repo.append_event(
            "sid1",
            SegmentEvent(
                job_id="sid1",
                index=i if i != 1 else 0,
                start=float(i),
                end=float(i) + 1,
                text=text,
                is_partial=not final,
                is_final=final,
                revision=0 if i != 1 else 1,
                provider="local",
            ),
        )
    repo.finish_session("sid1")
    finals = repo.session_finals("sid1")
    # Index 0 (revisado para "abc") + Index 2 ("x")
    assert len(finals) == 2
    assert finals[0]["text"] == "abc"


def test_capture_failure_stops_provider_and_marks_failed(tmp_db_path, monkeypatch):
    from unittest.mock import Mock

    import pytest

    from app.database.connection import get_connection
    from app.realtime.realtime_pipeline import RealtimePipeline
    from app.transcription.schemas import TranscriptionParams

    conn = get_connection(tmp_db_path)
    pipeline = RealtimePipeline(
        TranscriptionParams(device="cpu"),
        lambda _: None,
        profile="economy",
        repository=RealtimeRepository(conn),
    )
    stop = Mock()
    monkeypatch.setattr(pipeline.provider, "start", Mock())
    monkeypatch.setattr(pipeline.provider, "stop", stop)
    monkeypatch.setattr(
        "app.realtime.capture.MicrophoneCapture.start", Mock(side_effect=OSError("microfone"))
    )
    with pytest.raises(OSError, match="microfone"):
        pipeline.start()
    stop.assert_called_once()
    assert conn.execute("SELECT status FROM realtime_sessions").fetchone()["status"] == "failed"


def test_audio_server_unavailable_keeps_file_mode(monkeypatch):
    import builtins

    from app.realtime.capture import list_loopback_devices, list_microphones

    class AudioServerError(Exception):
        pass

    original = builtins.__import__

    def no_server(name, *args, **kwargs):
        if name in {"sounddevice", "soundcard"}:
            raise AudioServerError("no audio server")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_server)
    assert list_microphones() == []
    assert list_loopback_devices() == []
