from app.providers.base import TranscriptEvent
from app.realtime.stabilizer import TranscriptStabilizer


def _make(idx: int, text: str, *, is_final: bool = False, start: float = 0.0, end: float = 1.0):
    return TranscriptEvent(
        session_id="s",
        provider="local",
        index=idx,
        start=start,
        end=end,
        text=text,
        is_partial=not is_final,
        is_final=is_final,
    )


def test_partial_then_final_increments_revision():
    received = []
    stab = TranscriptStabilizer("job1", received.append)
    stab.handle(_make(0, "hello"))
    stab.handle(_make(0, "hello world"))
    stab.handle(_make(0, "hello world.", is_final=True))
    assert len(received) == 3
    assert received[0].revision == 0 and received[0].is_partial
    assert received[1].revision == 1 and received[1].is_partial
    assert received[2].revision == 2 and received[2].is_final and not received[2].is_partial
    assert all(ev.index == 0 for ev in received)


def test_finalized_segment_ignores_further_events():
    received = []
    stab = TranscriptStabilizer("j", received.append)
    stab.handle(_make(0, "a", is_final=True))
    stab.handle(_make(0, "a different"))
    assert len(received) == 1


def test_duplicate_text_suppressed_while_partial():
    received = []
    stab = TranscriptStabilizer("j", received.append)
    stab.handle(_make(0, "hi"))
    stab.handle(_make(0, "hi"))
    assert len(received) == 1


def test_different_provider_indices_get_unique_global_indices():
    received = []
    stab = TranscriptStabilizer("j", received.append)
    stab.handle(_make(0, "one", is_final=True))
    stab.handle(_make(1, "two", is_final=True))
    assert received[0].index == 0
    assert received[1].index == 1


def test_empty_text_ignored():
    received = []
    stab = TranscriptStabilizer("j", received.append)
    stab.handle(_make(0, "   "))
    assert received == []
