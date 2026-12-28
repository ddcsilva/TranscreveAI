"""Sem dispositivos físicos ou chamadas de rede."""

from contextlib import closing
from time import sleep
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from app.database.connection import get_connection
from app.database.library import Preferences
from app.database.realtime_repo import RealtimeRepository
from app.database.session_service import SessionService
from app.realtime.capture import LoopbackCapture, MicrophoneCapture
from app.realtime.realtime_pipeline import RealtimePipeline
from app.realtime.sync import AudioRouter, Timeline
from app.transcription.schemas import TranscriptionParams


def test_clock_drift_gap_and_bounded_alignment():
    pulses = {"mic": [], "loopback": []}
    total = 0

    def emit(group):
        nonlocal total
        for name, data in group.items():
            assert len(data) == len(group["mic"])
            if max(data) > 0.4:
                pulses[name].append(total + np.argmax(data))
        total += len(group["mic"])

    timeline = Timeline(tuple(pulses), emit)
    # Relógio do sistema 0,2% mais lento. Pulsos no mesmo instante físico.
    packets = []
    for name, dt in (("mic", 0.1), ("loopback", 0.1002)):
        for i in range(int(180 / dt)):
            if name == "loopback" and 800 <= i < 805:
                continue
            packets.append(((i + 1) * dt, name, dt))
    for end, name, dt in sorted(packets):
        data = np.zeros(1600, dtype=np.float32)
        for instant in (1.05, 175.05):
            if end - dt <= instant < end:
                i = int((instant - end + dt) * 1600 / dt)
                data[i : i + 10] = 1
        timeline.add(name, data, end)
        assert len(timeline.pending) <= 5
    timeline.finish()
    assert timeline.gaps
    assert len(pulses["mic"]) == len(pulses["loopback"]) == 2
    errors = np.abs(np.subtract(pulses["mic"], pulses["loopback"])) / 16
    print("Divergência em ms", errors)
    assert max(errors) <= 100
    assert total == 180 * 16000


def test_overflow_and_write_failure_leave_asr_running():
    rec = Mock()
    rec.write.side_effect = OSError("sem espaço")
    results = []
    router = AudioRouter(("mic",), results.append, rec, capacity=1)
    for _ in range(2):
        router.submit("mic", np.ones(1600, dtype=np.float32))
    assert router.failed
    router.start()
    router.stop()
    assert router.partial and router.disk_error
    assert len(results) == 1


def test_delayed_tail_saved_once_without_recording(monkeypatch, tmp_db_path, tmp_path):
    def transcribe(_):
        sleep(5.1)
        return [SimpleNamespace(text="última frase")], {}

    events = []
    with closing(get_connection(tmp_db_path)) as conn:
        root = tmp_path / "audio"
        Preferences(str(root)).save(conn)
        pipeline = RealtimePipeline(
            TranscriptionParams(), events.append, source="mix", repository=RealtimeRepository(conn)
        )
        pipeline.provider._engine_factory = lambda _: SimpleNamespace(transcribe=transcribe)
        # O sinal do teste não é voz, e o detector real o descartaria.
        pipeline.provider._find_speech = lambda audio: [(0, len(audio))]
        for capture in (MicrophoneCapture, LoopbackCapture):
            monkeypatch.setattr(
                capture, "start", lambda self: self._on_audio(np.ones(1600, dtype=np.float32))
            )
        pipeline.start()
        assert pipeline.stop() == "finished"
        pipeline.stop()
        assert len(events) == 1
        assert not list(root.iterdir())
        assert not conn.execute("SELECT 1 FROM recording_tracks").fetchall()
        with closing(SessionService(tmp_db_path)) as svc:
            output = svc.reexport("realtime", pipeline.session_id, "txt", tmp_path / "texto.txt")
            assert output.read_text().count("última frase") == 1


def test_mix_and_record_are_local_only():
    for mode, record in (("mix", False), ("mic", True)):
        provider = Mock()
        provider.name = "deepgram"
        rt = RealtimePipeline(
            TranscriptionParams(), Mock(), source=mode, provider=provider, record=record
        )
        with pytest.raises(ValueError, match="local"):
            rt.start()
        provider.start.assert_not_called()


def test_dual_capture_uses_short_reads_and_records_aligned_blocks(
    tmp_db_path, tmp_path, monkeypatch
):
    """O driver pode entregar os blocos grandes em rajadas no PipeWire."""
    import wave

    from app.database.library import media_paths
    from app.realtime import sync
    from app.realtime.capture import BLOCK_SIZE, SAMPLE_RATE

    frames = []
    provider = SimpleNamespace(
        name="local", start=lambda: None, stop=lambda: None, feed_audio=frames.append
    )
    with closing(get_connection(tmp_db_path)) as conn:
        Preferences(str(tmp_path / "tracks")).save(conn)
        rt = RealtimePipeline(
            TranscriptionParams(),
            lambda _: None,
            source="mix",
            record=True,
            provider=provider,
            repository=RealtimeRepository(conn),
        )
        inputs = []

        def collect(capture):
            inputs.append(capture)

        for kind in (LoopbackCapture, MicrophoneCapture):
            monkeypatch.setattr(kind, "start", collect)
        clock = 0
        monkeypatch.setattr(sync, "monotonic", lambda: clock)
        rt.start()
        try:
            mic, system = inputs
            size = mic._block_size
            assert size == system._block_size == SAMPLE_RATE // 50
            for i in range(50):
                clock = (i + 1) * size / SAMPLE_RATE
                mic._on_audio(np.full(size, 0.25, np.float32))
                system._on_audio(np.full(size, 0.75, np.float32))
        finally:
            status = rt.stop()
        assert status == "finished"
        assert len(frames) == 10 and all(
            len(b) == BLOCK_SIZE and np.allclose(b, 0.5) for b in frames
        )
        paths = media_paths(conn, rt.session_id)
        for key, value in (("mic", 0.25), ("loopback", 0.75)):
            with wave.open(str(paths[key])) as wav:
                assert wav.getnframes() == SAMPLE_RATE
                assert np.allclose(
                    np.frombuffer(wav.readframes(SAMPLE_RATE), dtype="<i2") / 32767,
                    value,
                    atol=0.0001,
                )


def test_acoustic_probe_detects_known_delay_and_rejects_silence():
    from scripts.check_dual_audio import find_markers, make_probe

    signal, pulse = make_probe()
    delayed = np.pad(signal, (416, 0))
    assert np.array_equal(find_markers(delayed, pulse) - find_markers(signal, pulse), [416] * 4)
    with pytest.raises(ValueError, match="insuficiente"):
        find_markers(np.zeros_like(signal), pulse)
