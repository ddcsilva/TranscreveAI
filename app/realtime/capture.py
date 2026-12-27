"""Captura de audio: microfone via sounddevice, loopback via soundcard (opcional)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from app.core.logging import get_logger

log = get_logger(__name__)

SAMPLE_RATE = 16000
BLOCK_SIZE = 1600  # 100ms

AudioCallback = Callable[[np.ndarray], None]


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    kind: str  # "mic" | "loopback"


def list_microphones() -> list[AudioDevice]:
    try:
        import sounddevice as sd  # type: ignore

        inputs = sd.query_devices()
    # PortAudioError pode ocorrer no próprio import, antes de sd existir.
    except Exception as exc:
        log.warning("microphone_enumeration_failed", error=str(exc))
        return []
    devices = []
    for i, d in enumerate(inputs):
        if d.get("max_input_channels", 0) > 0:
            devices.append(AudioDevice(index=i, name=str(d["name"]), kind="mic"))
    return devices


def list_loopback_devices() -> list[AudioDevice]:
    """Loopback requer ``soundcard`` (extra ``loopback``)."""
    try:
        import soundcard as sc  # type: ignore
    except ImportError:
        return []
    except Exception as exc:
        log.warning("loopback_unavailable", error=str(exc))
        return []
    devices = []
    try:
        for i, spk in enumerate(sc.all_speakers()):
            devices.append(AudioDevice(index=i, name=str(spk.name), kind="loopback"))
    except Exception as e:  # noqa: BLE001
        log.warning("loopback_enumeration_failed", error=str(e))
    return devices


class MicrophoneCapture:
    """Captura microfone via sounddevice em thread interna."""

    def __init__(
        self,
        on_audio: AudioCallback,
        device: int | None = None,
        sample_rate: int = SAMPLE_RATE,
        block_size: int = BLOCK_SIZE,
    ) -> None:
        self._on_audio = on_audio
        self._device = device
        self._sample_rate = sample_rate
        self._block_size = block_size
        self._stream = None
        self._running = False

    def start(self) -> None:
        import sounddevice as sd  # type: ignore

        def _cb(indata, frames, time_info, status):  # noqa: ANN001, ARG001
            if status:
                log.debug("sd_status", status=str(status))
            mono = indata[:, 0] if indata.ndim > 1 else indata
            self._on_audio(np.asarray(mono, dtype=np.float32))

        self._stream = sd.InputStream(
            samplerate=self._sample_rate,
            blocksize=self._block_size,
            channels=1,
            dtype="float32",
            device=self._device,
            callback=_cb,
        )
        self._stream.start()
        self._running = True
        log.info("mic_started", device=self._device, sr=self._sample_rate)

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
                self._running = False
        log.info("mic_stopped")


class LoopbackCapture:
    """Captura loopback de speaker via soundcard. Disponivel apenas com extra 'loopback'."""

    def __init__(
        self,
        on_audio: AudioCallback,
        sample_rate: int = SAMPLE_RATE,
        block_size: int = BLOCK_SIZE,
    ) -> None:
        self._on_audio = on_audio
        self._sample_rate = sample_rate
        self._block_size = block_size
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        try:
            import soundcard as sc  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "Loopback requer extra 'loopback': pip install -e \".[loopback]\""
            ) from e

        def _loop() -> None:
            try:
                default_spk = sc.default_speaker()
                mic = sc.get_microphone(id=str(default_spk.name), include_loopback=True)
                with mic.recorder(samplerate=self._sample_rate, channels=1) as rec:
                    while not self._stop.is_set():
                        data = rec.record(numframes=self._block_size)
                        mono = data[:, 0] if data.ndim > 1 else data
                        self._on_audio(np.asarray(mono, dtype=np.float32))
            except Exception as e:  # noqa: BLE001
                log.error("loopback_capture_failed", error=str(e))

        self._stop.clear()
        self._thread = threading.Thread(target=_loop, name="LoopbackCapture", daemon=True)
        self._thread.start()
        log.info("loopback_started")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        log.info("loopback_stopped")
