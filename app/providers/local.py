"""LocalRealtimeProvider: chunking + VAD heuristico + faster-whisper.

Estrategia: acumula audio em buffer, emite chunk quando atinge `chunk_seconds`
(com overlap pequeno preservado para o proximo chunk), transcreve em thread worker
e emite eventos parciais. Cada chunk transcrito vira um `index` distinto e e
emitido como `is_final=True` (modelo local nao revisita um chunk passado).
"""
from __future__ import annotations

import queue
import threading
from typing import Any

import numpy as np

from app.core.logging import get_logger
from app.providers.base import (
    EventCallback,
    ProviderCapabilities,
    RealtimeProvider,
    TranscriptEvent,
)
from app.transcription.engine import TranscriptionEngine
from app.transcription.schemas import TranscriptionParams

log = get_logger(__name__)

SAMPLE_RATE = 16000


def _rms(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


class LocalRealtimeProvider(RealtimeProvider):
    name = "local"
    capabilities = ProviderCapabilities(
        supports_realtime=True,
        supports_batch=False,
        supports_diarization=False,
        supports_word_timestamps=True,
        requires_network=False,
        requires_api_key=False,
    )

    def __init__(
        self,
        session_id: str,
        on_event: EventCallback,
        *,
        params: TranscriptionParams,
        chunk_seconds: float = 1.5,
        overlap_seconds: float = 0.3,
        vad_enabled: bool = True,
        silence_rms: float = 0.005,
        engine_factory: Any | None = None,
    ) -> None:
        super().__init__(session_id, on_event)
        self.params = params
        self.chunk_samples = int(chunk_seconds * SAMPLE_RATE)
        self.overlap_samples = int(overlap_seconds * SAMPLE_RATE)
        self.vad_enabled = vad_enabled
        self.silence_rms = silence_rms
        self._engine_factory = engine_factory or (lambda p: TranscriptionEngine(p))
        self._engine: Any | None = None
        self._buffer = np.zeros(0, dtype=np.float32)
        self._buffer_offset = 0.0  # tempo (s) onde o buffer atual comeca
        self._chunk_index = 0
        self._queue: queue.Queue[tuple[int, float, np.ndarray] | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self._engine = self._engine_factory(self.params)
        self._worker = threading.Thread(target=self._consume, name="LocalRTWorker", daemon=True)
        self._worker.start()
        log.info("local_provider_started", model=self.params.model, device=self.params.device)

    def feed_audio(self, samples: np.ndarray) -> None:
        if samples.dtype != np.float32:
            samples = samples.astype(np.float32)
        with self._lock:
            self._buffer = np.concatenate([self._buffer, samples])
            while len(self._buffer) >= self.chunk_samples:
                chunk = self._buffer[: self.chunk_samples]
                start_t = self._buffer_offset
                advance = self.chunk_samples - self.overlap_samples
                self._buffer = self._buffer[advance:]
                self._buffer_offset += advance / SAMPLE_RATE
                idx = self._chunk_index
                self._chunk_index += 1
                if self.vad_enabled:
                    rms_val = _rms(chunk)
                    if rms_val < self.silence_rms:
                        log.debug("chunk_silenced", idx=idx, rms=rms_val)
                        continue
                self._queue.put((idx, start_t, chunk.copy()))

    def stop(self) -> None:
        self._queue.put(None)
        if self._worker is not None:
            self._worker.join(timeout=5)
            self._worker = None
        with self._lock:
            self._buffer = np.zeros(0, dtype=np.float32)
        log.info("local_provider_stopped")

    def _consume(self) -> None:
        assert self._engine is not None
        while True:
            item = self._queue.get()
            if item is None:
                return
            idx, start_t, audio = item
            try:
                segments, _info = self._engine.transcribe(audio)
            except Exception as e:  # noqa: BLE001
                log.warning("local_transcribe_error", error=str(e))
                continue
            text = " ".join(s.text.strip() for s in segments if s.text.strip())
            if not text:
                continue
            duration = len(audio) / SAMPLE_RATE
            self.on_event(
                TranscriptEvent(
                    session_id=self.session_id,
                    provider=self.name,
                    index=idx,
                    start=start_t,
                    end=start_t + duration,
                    text=text,
                    is_partial=False,
                    is_final=True,
                )
            )
