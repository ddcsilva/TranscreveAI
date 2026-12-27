"""A captura de loopback não deve abrir um microfone físico."""

import sys
import threading
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.realtime.capture import LoopbackCapture, MicrophoneCapture, list_loopback_devices


def test_loopback_rejects_physical_microphone(monkeypatch):
    sc = MagicMock()
    sc.default_speaker.return_value.id = "out"
    mic = MagicMock(id="out", isloopback=False)
    sc.all_microphones.return_value = [mic]
    monkeypatch.setitem(sys.modules, "soundcard", sc)
    assert not list_loopback_devices()
    with pytest.raises(RuntimeError, match="monitor"):
        LoopbackCapture(lambda data: None).start()
    mic.recorder.assert_not_called()


@pytest.mark.parametrize("device", ["out", "out.monitor"])
def test_loopback_selects_matching_output(monkeypatch, device):
    sc = MagicMock()
    sc.default_speaker.return_value.id = "out"
    other = MagicMock(id="other", isloopback=True)
    monitor = MagicMock(id=device, isloopback=True)
    sc.all_microphones.return_value = [other, monitor]
    monkeypatch.setitem(sys.modules, "soundcard", sc)
    received = threading.Event()

    def deliver(data):
        assert np.allclose(data, [0.5])
        received.set()

    capture = LoopbackCapture(deliver)
    recorder = monitor.recorder.return_value.__enter__.return_value
    recorder.record.return_value = np.array([[1.0, 0.0]])
    try:
        capture.start()
        assert received.wait(1)
    finally:
        capture.stop()
    other.recorder.assert_not_called()
    monitor.recorder.assert_called_once()


def test_loopback_reports_recorder_error(monkeypatch):
    sc = MagicMock()
    sc.default_speaker.return_value.id = "out"
    monitor = MagicMock(id="out.monitor", isloopback=True)
    monitor.recorder.return_value.__enter__.side_effect = OSError("indisponível")
    sc.all_microphones.return_value = [monitor]
    monkeypatch.setitem(sys.modules, "soundcard", sc)
    with pytest.raises(RuntimeError, match="indisponível"):
        LoopbackCapture(lambda data: None).start()


def test_microphone_retains_copy_and_closes_after_error(monkeypatch):
    sd = MagicMock()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    samples = []
    mic = MicrophoneCapture(samples.append)
    mic.start()
    data = np.ones((5, 1), dtype=np.float32)
    sd.InputStream.call_args.kwargs["callback"](data, 5, None, None)
    data.fill(0)
    assert samples[0].sum() == 5
    sd.InputStream.return_value.stop.side_effect = OSError()
    with pytest.raises(OSError):
        mic.stop()
    sd.InputStream.return_value.close.assert_called_once()
