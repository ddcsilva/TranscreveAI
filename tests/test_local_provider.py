import numpy as np

from app.providers.local import SAMPLE_RATE, LocalRealtimeProvider
from app.transcription.schemas import TranscriptionParams


class _FakeSeg:
    def __init__(self, text, start=0.0, end=1.0):
        self.text = text
        self.start = start
        self.end = end


class _FakeEngine:
    def __init__(self, params, texts=("oi", "mundo", "fim")):
        self._iter = iter(texts)

    def transcribe(self, audio):
        try:
            text = next(self._iter)
        except StopIteration:
            text = ""
        return [_FakeSeg(text)], {}


def test_local_provider_emits_events_for_each_chunk():
    events = []
    params = TranscriptionParams(model="distil-large-v3", device="cpu", compute_type="int8")

    prov = LocalRealtimeProvider(
        session_id="s",
        on_event=events.append,
        params=params,
        chunk_seconds=1.0,
        overlap_seconds=0.0,
        engine_factory=lambda p: _FakeEngine(p, texts=("a", "b", "c")),
    )
    prov.start()
    try:
        # 3 chunks de 1s cada
        for _ in range(3):
            prov.feed_audio(np.ones(SAMPLE_RATE, dtype=np.float32) * 0.1)
    finally:
        prov.stop()

    assert len(events) == 3
    assert [e.text for e in events] == ["a", "b", "c"]
    assert all(e.is_final and not e.is_partial for e in events)
    assert events[0].index == 0 and events[2].index == 2
    assert events[1].start == 1.0  # second chunk starts at 1s


def test_local_provider_passes_all_chunks_to_engine():
    """Sem pre-filtro RMS: chunks silenciosos chegam ao engine (VAD do faster-whisper filtra)."""
    events = []
    params = TranscriptionParams(model="x", device="cpu", compute_type="int8")
    prov = LocalRealtimeProvider(
        session_id="s",
        on_event=events.append,
        params=params,
        chunk_seconds=1.0,
        overlap_seconds=0.0,
        engine_factory=lambda p: _FakeEngine(p, texts=("X", "Y")),
    )
    prov.start()
    try:
        prov.feed_audio(np.zeros(SAMPLE_RATE, dtype=np.float32))  # silencio
        prov.feed_audio(np.ones(SAMPLE_RATE, dtype=np.float32) * 0.5)  # audio real
    finally:
        prov.stop()
    # ambos chegam ao engine; fake engine retorna texto para os dois
    assert len(events) == 2
    assert [e.text for e in events] == ["X", "Y"]


def test_flushes_short_tail_without_repeating_overlap():
    for size, count in [(0, 0), (8000, 1), (16000, 1), (24000, 2)]:
        events = []
        provider = LocalRealtimeProvider(
            "sid",
            events.append,
            params=TranscriptionParams(),
            chunk_seconds=1,
            overlap_seconds=0.25,
            engine_factory=_FakeEngine,
        )
        provider.start()
        provider.feed_audio(np.ones(size, dtype=np.float32))
        provider.stop()
        assert len(events) == count
        if count:
            assert events[-1].end == size / SAMPLE_RATE


def test_rejects_non_advancing_window():
    import pytest

    with pytest.raises(ValueError):
        LocalRealtimeProvider(
            "sid", lambda _: None, params=TranscriptionParams(), chunk_seconds=1, overlap_seconds=1
        )
