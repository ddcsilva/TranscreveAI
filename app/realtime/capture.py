"""Captura de audio: microfone via sounddevice, loopback via soundcard (opcional)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from app.core.logging import get_logger

log = get_logger(__name__)

SAMPLE_RATE = 16000
BLOCK_SIZE = SAMPLE_RATE // 10  # Bloco de 100 ms enviado ao gravador e ao ASR.
# Com buffers de 100 ms, o PortAudio pode entregar várias leituras em rajada.
# Ler em 20 ms limita esse atraso antes do alinhamento pelo relógio comum.
INPUT_FRAMES = SAMPLE_RATE // 50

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
        for i, mic in enumerate(sc.all_microphones(include_loopback=True)):
            if getattr(mic, "isloopback", False):
                devices.append(AudioDevice(index=i, name=str(mic.name), kind="loopback"))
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
        block_size: int = INPUT_FRAMES,
    ) -> None:
        self.error = False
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
                self.error = True
                log.debug("sd_status", status=str(status))
            mono = indata[:, 0] if indata.ndim > 1 else indata
            self._on_audio(np.array(mono, dtype=np.float32, copy=True))

        def finished():
            if self._running:
                self.error = True

        self._stream = sd.InputStream(
            samplerate=self._sample_rate,
            blocksize=self._block_size,
            channels=1,
            dtype="float32",
            device=self._device,
            callback=_cb,
            finished_callback=finished,
        )
        self._running = True
        try:
            self._stream.start()
        except Exception:
            self._running = False
            self._stream.close()
            self._stream = None
            raise
        log.info("mic_started", device=self._device, sr=self._sample_rate)

    def stop(self) -> None:
        if self._stream is not None:
            stream, self._stream = self._stream, None
            self._running = False
            try:
                stream.stop()
            finally:
                stream.close()
        log.info("mic_stopped")


class LoopbackCapture:
    """Captura loopback de speaker via soundcard. Disponivel apenas com extra 'loopback'."""

    def __init__(
        self,
        on_audio: AudioCallback,
        sample_rate: int = SAMPLE_RATE,
        block_size: int = INPUT_FRAMES,
    ) -> None:
        self.error = False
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

        ready = threading.Event()
        errors: list[Exception] = []

        def _loop() -> None:
            try:
                default_spk = sc.default_speaker()
                # WASAPI usa o ID da saída. O PulseAudio adiciona ".monitor".
                # Uma busca aproximada pelo nome pode selecionar um microfone físico.
                ids = {default_spk.id, f"{default_spk.id}.monitor"}
                mic = next(
                    (
                        m
                        for m in sc.all_microphones(include_loopback=True)
                        if getattr(m, "isloopback", False) and m.id in ids
                    ),
                    None,
                )
                if mic is None:
                    raise RuntimeError("A saída padrão não oferece monitor de áudio.")
                with mic.recorder(samplerate=self._sample_rate, blocksize=self._block_size) as rec:
                    ready.set()
                    while not self._stop.is_set():
                        data = rec.record(numframes=self._block_size)
                        mono = data.mean(axis=1) if data.ndim > 1 else data
                        self._on_audio(np.asarray(mono, dtype=np.float32))
            except Exception as e:  # noqa: BLE001
                self.error = True
                if not ready.is_set():
                    errors.append(e)
                    ready.set()
                log.error("loopback_capture_failed", error=str(e))

        self._stop.clear()
        self._thread = threading.Thread(target=_loop, name="LoopbackCapture", daemon=True)
        self._thread.start()
        if not ready.wait(timeout=5):
            self.stop()
            raise RuntimeError("Tempo esgotado ao iniciar o loopback.")
        if errors:
            self.stop()
            raise RuntimeError(f"Não foi possível abrir o loopback: {errors[0]}") from errors[0]
        log.info("loopback_started")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            if self._thread.is_alive():
                self.error = True
            self._thread = None
        log.info("loopback_stopped")


def probe_levels(source: str, device: int | None = None, seconds: float = 3):
    """Amostragem local, somente por ação explícita. Descarta o sinal após medir o pico."""
    from contextlib import ExitStack
    from time import sleep

    names = ("mic", "loopback") if source == "mix" else (source,)
    levels = dict.fromkeys(names, 0.0)
    with ExitStack() as stack:
        for name in names:

            def update(block, key=name):
                levels[key] = max(levels[key], float(np.max(np.abs(block))))

            capture = (
                MicrophoneCapture(update, device) if name == "mic" else LoopbackCapture(update)
            )
            stack.callback(capture.stop)
            capture.start()
        sleep(seconds)
    return levels
