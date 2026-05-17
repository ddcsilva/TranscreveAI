from pathlib import Path

from app.core.events import SegmentEvent
from app.database.connection import get_connection
from app.database.realtime_repo import RealtimeRepository


def test_session_and_events_roundtrip(tmp_db_path: Path):
    conn = get_connection(tmp_db_path)
    repo = RealtimeRepository(conn)
    repo.start_session("sid1", profile="balanced", provider="local",
                       model="distil-large-v3", language="pt", source="mic")
    for i, (text, final) in enumerate([("a", False), ("abc", True), ("x", True)]):
        repo.append_event(
            "sid1",
            SegmentEvent(job_id="sid1", index=i if i != 1 else 0,
                         start=float(i), end=float(i)+1, text=text,
                         is_partial=not final, is_final=final, revision=0 if i != 1 else 1,
                         provider="local"),
        )
    repo.finish_session("sid1")
    finals = repo.session_finals("sid1")
    # Index 0 (revisado para "abc") + Index 2 ("x")
    assert len(finals) == 2
    assert finals[0]["text"] == "abc"
