import time
from types import SimpleNamespace

import numpy as np
import pytest

from app.providers import local
from app.providers.local import SAMPLE_RATE, LocalRealtimeProvider, pause_after
from app.transcription.schemas import TranscriptionParams

PT = TranscriptionParams(language="pt")


def loud(audio):
    """Substitui o detector de voz: som é voz, com pausas de meio segundo ou mais."""
    voiced = np.flatnonzero(np.abs(audio) > 0.01)
    if not len(voiced):
        return []
    breaks = np.flatnonzero(np.diff(voiced) >= SAMPLE_RATE // 2)
    starts = [voiced[0], *voiced[breaks + 1]]
    return [
        (int(a), int(b) + 1) for a, b in zip(starts, [*voiced[breaks], voiced[-1]], strict=True)
    ]


class FakeEngine:
    """Devolve a duração ouvida, para conferir o que chegou ao modelo."""

    def __init__(self, params, info=()):
        self.params, self.info = params, iter(info)
        self.heard, self.languages = [], []

    def transcribe(self, audio):
        self.heard.append(len(audio) / SAMPLE_RATE)
        self.languages.append(self.params.language)
        text = f"{self.heard[-1]:.1f}s"
        return [SimpleNamespace(text=text)], next(self.info, {})


def voice(seconds):
    return np.full(int(seconds * SAMPLE_RATE), 0.2, dtype=np.float32)


def quiet(seconds):
    return np.zeros(int(seconds * SAMPLE_RATE), dtype=np.float32)


def run(*blocks, params=PT, engine=None, chunk=1.0):
    events = []
    engine = engine or FakeEngine(params)
    provider = LocalRealtimeProvider(
        "s",
        events.append,
        params=params,
        chunk_seconds=chunk,
        engine_factory=lambda _: engine,
        speech_finder=loud,
    )
    provider.start()
    for block in blocks:
        provider.feed_audio(block)
    provider.stop()
    return [e for e in events if e.is_final], engine, provider


def test_speech_ends_at_the_pause_and_keeps_its_time():
    finals, _, provider = run(np.concatenate([voice(3), quiet(1), voice(2.5), quiet(1)]))
    assert [(e.index, e.start, e.end) for e in finals] == [(0, 0, 3), (1, 4, 6.5)]
    assert not provider.partial


def test_open_speech_is_shown_and_then_replaced():
    events = []
    provider = LocalRealtimeProvider(
        "s",
        events.append,
        params=PT,
        chunk_seconds=1,
        engine_factory=FakeEngine,
        speech_finder=loud,
    )
    provider.start()
    provider.feed_audio(voice(1.5))
    deadline = time.monotonic() + 3
    while not events and time.monotonic() < deadline:
        time.sleep(0.005)
    assert [(e.index, e.is_partial, e.text) for e in events] == [(0, True, "1.5s")]
    provider.feed_audio(np.concatenate([voice(1), quiet(1)]))
    provider.stop()
    assert events[-1].is_final and events[-1].index == 0 and events[-1].end == 2.5


def test_silence_never_reaches_the_model():
    finals, engine, _ = run(quiet(5), quiet(5))
    assert finals == [] and engine.heard == []


@pytest.mark.parametrize("size,count", [(0, 0), (0.5, 1), (1, 1), (1.5, 1)])
def test_short_tail_is_kept_when_stopping(size, count):
    finals, _, _ = run(voice(size))
    assert len(finals) == count
    if count:
        assert finals[-1].end == size


def test_long_speech_is_split_where_it_is_quietest():
    audio = voice(30)
    for second in (10, 20):  # respiros curtos demais para contar como pausa
        audio[second * SAMPLE_RATE : int((second + 0.2) * SAMPLE_RATE)] = 0.02
    finals, engine, _ = run(audio)
    assert [round(e.start) for e in finals] == [0, 10, 20]
    # Nada se perde nem se repete entre um trecho e outro.
    assert sum(engine.heard) == pytest.approx(30, abs=0.01)


def test_language_waits_for_enough_audio_and_then_stays():
    detect = TranscriptionParams(language=None)
    engine = FakeEngine(detect, [{"language": "pt", "language_probability": 0.9}])
    speech = np.concatenate([voice(1.5), quiet(0.7), voice(3), quiet(1), voice(3), quiet(1)])
    finals, _, _ = run(speech, params=detect, engine=engine, chunk=20)
    # A primeira pausa vem cedo demais para reconhecer o idioma.
    assert finals[0].end > local.LANGUAGE_SEC - 1
    assert engine.languages == [None, "pt"]


def test_doubtful_language_is_decided_by_the_whole_conversation():
    detect = TranscriptionParams(language=None)
    guesses = [("es", 0.3), ("pt", 0.4), ("pt", 0.4), ("en", 0.4)]
    engine = FakeEngine(
        detect, [{"language": code, "language_probability": p} for code, p in guesses]
    )
    sentence = np.concatenate([voice(5.5), quiet(1)])
    run(np.concatenate([sentence] * 4), params=detect, engine=engine, chunk=60)
    assert engine.params.language == "pt"


def test_falling_behind_joins_sentences_before_losing_any():
    second = SAMPLE_RATE
    spans = [(0, 3 * second), (4 * second, 7 * second), (8 * second, 11 * second)]
    assert pause_after(spans, 20 * second, 2 * second) == int(3.5 * second)
    assert pause_after(spans, 20 * second, 2 * second, behind=True) == int(7.5 * second)
    assert pause_after([(0, second)], second, 2 * second) is None


def test_audio_beyond_the_limit_is_reported(monkeypatch):
    monkeypatch.setattr(local, "BACKLOG_SEC", 20)
    finals, _, provider = run(voice(50))
    assert provider.partial and "não acompanha" in provider.error
    assert finals[0].start == 30 and finals[-1].end == 50


def test_rejects_an_empty_interval():
    with pytest.raises(ValueError):
        LocalRealtimeProvider("s", lambda _: None, params=PT, chunk_seconds=0)


def test_model_failure_is_reported_at_start():
    class Broken:
        def __init__(self, _):
            pass

        def load(self):
            raise RuntimeError("cuBLAS indisponível")

    provider = LocalRealtimeProvider(
        "s", lambda _: None, params=TranscriptionParams(), engine_factory=Broken
    )
    with pytest.raises(RuntimeError, match="cuBLAS"):
        provider.start()
    assert provider._worker is None


def test_repeated_failures_expose_a_reason():
    class Broken:
        def __init__(self, _):
            pass

        def transcribe(self, _):
            raise RuntimeError("CUDA out of memory")

    provider = LocalRealtimeProvider(
        "s", lambda _: None, params=PT, engine_factory=Broken, speech_finder=loud
    )
    provider.start()
    provider.feed_audio(voice(2))
    provider.stop()
    assert provider.partial and "memória" in provider.error.lower()
