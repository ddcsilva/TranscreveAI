"""Pipeline de tempo real: captura -> buffer -> transcricao periodica.

Estrategia MVP: a cada ``window_seconds``, transcreve a janela acumulada com VAD
e emite segmentos parciais. Para producao, considere chunking baseado em silencio
detectado pelo Silero VAD standalone.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

import numpy as np

from app.core.events import SegmentEvent
from app.core.logging import get_logger
from app.transcription.engine import TranscriptionEngine
from app.transcription.schemas import TranscriptionParams

from .capture import LoopbackCapture, MicrophoneCapture
from .stream_buffer import StreamBuffer

log = get_logger(__name__)

SegmentCb = Callable[[SegmentEvent], None]


class RealtimePipeline:
    """Pipeline em tempo real para microfone ou loopback."""

    def __init__(
        self,
        params: TranscriptionParams,
        on_segment: SegmentCb,
        *,
        source: str = "mic",  # "mic" | "loopback"
        device: int | None = None,
        window_seconds: float = 5.0,
        max_buffer_seconds: float = 30.0,
    ) -> None:
        self.params = params
        self.on_segment = on_segment
        self.source = source
        self.device = device
        self.window_seconds = window_seconds
        self._buffer = StreamBuffer(max_buffer_seconds)
        self._engine = TranscriptionEngine(params)
        self._stop = threading.Event()
        self._consumer: threading.Thread | None = None
        self._capture: MicrophoneCapture | LoopbackCapture | None = None
        self._job_id = "realtime"
        self._next_index = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        self._stop.clear()
        if self.source == "loopback":
            self._capture = LoopbackCapture(on_audio=self._buffer.write)
        else:
            self._capture = MicrophoneCapture(on_audio=self._buffer.write, device=self.device)
        self._capture.start()
        self._consumer = threading.Thread(target=self._loop, name="RTConsumer", daemon=True)
        self._consumer.start()
        log.info("realtime_started", source=self.source)

    def _loop(self) -> None:
        while not self._stop.is_set():
            time.sleep(self.window_seconds)
            audio = self._buffer.read_all()
            if audio.size < 16000:  # menos de 1s -> ignora
                continue
            # faster-whisper aceita np.ndarray float32 mono a 16k diretamente
            try:
                segments, _info = self._engine.transcribe(audio)  # type: ignore[arg-type]
            except Exception as e:  # noqa: BLE001
                log.warning("realtime_transcribe_error", error=str(e))
                continue
            with self._lock:
                for seg in segments:
                    self.on_segment(
                        SegmentEvent(
                            job_id=self._job_id,
                            index=self._next_index,
                            start=seg.start,
                            end=seg.end,
                            text=seg.text,
                            is_partial=True,
                        )
                    )
                    self._next_index += 1
            # Limpa buffer para nao re-transcrever (estrategia simples; trade-off de contexto)
            self._buffer.clear()

    def stop(self) -> None:
        self._stop.set()
        if self._capture is not None:
            self._capture.stop()
            self._capture = None
        if self._consumer is not None:
            self._consumer.join(timeout=3)
            self._consumer = None
        log.info("realtime_stopped")
