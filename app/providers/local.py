"""Reconhecimento ao vivo com faster-whisper.

O áudio se acumula até uma pausa na fala. Enquanto ela não vem, o trecho aberto é
transcrito de novo a cada ``chunk_seconds`` e emitido como provisório. Na pausa, a
versão final usa o mesmo ``index``. Cortar em intervalos fixos partia palavras ao meio.

O Whisper erra o idioma em trechos de um ou dois segundos. Sem idioma escolhido, a
primeira fala final espera mais áudio e o idioma reconhecido vale para a sessão.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Callable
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
PAUSE_SEC = 0.5
MIN_SPEECH_SEC = 2  # trechos menores saem piores e gastam o mesmo tempo do modelo
MAX_SPEECH_SEC = 12  # quem fala sem pausar ainda recebe texto final
LANGUAGE_SEC = 5  # mínimo para reconhecer o idioma
BACKLOG_SEC = 60

Spans = list[tuple[int, int]]


def find_speech(audio: np.ndarray) -> Spans:
    """Trechos com voz, em amostras, separados por pausas."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(min_silence_duration_ms=int(PAUSE_SEC * 1000), speech_pad_ms=100)
    return [(s["start"], s["end"]) for s in get_speech_timestamps(audio, options)]


def pause_after(spans: Spans, length: int, minimum: int, *, behind: bool = False) -> int | None:
    """Onde fechar a fala: na primeira pausa após ``minimum`` ou, com atraso, na última."""
    limit = MAX_SPEECH_SEC * SAMPLE_RATE
    cuts = [(end + start) // 2 for (_, end), (start, _) in zip(spans, spans[1:], strict=False)]
    if length - spans[-1][1] >= PAUSE_SEC * SAMPLE_RATE:
        cuts.append(length)
    cuts = [cut for cut in cuts if minimum <= cut <= limit]
    if not cuts:
        return None
    return cuts[-1 if behind else 0]


def quietest_point(audio: np.ndarray) -> int:
    """Ponto de menor volume perto do limite, para não cortar no meio de uma palavra."""
    limit, frame = MAX_SPEECH_SEC * SAMPLE_RATE, SAMPLE_RATE // 10
    first = limit - 4 * SAMPLE_RATE
    frames = audio[first:limit].reshape(-1, frame)
    return first + int(np.argmin(np.square(frames).mean(axis=1))) * frame + frame // 2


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
        engine_factory: Any | None = None,
        speech_finder: Callable[[np.ndarray], Spans] = find_speech,
    ) -> None:
        super().__init__(session_id, on_event)
        self.params = params
        self.chunk_samples = int(chunk_seconds * SAMPLE_RATE)
        if self.chunk_samples <= 0:
            raise ValueError("O intervalo entre as leituras deve ser maior que zero.")
        self._engine_factory = engine_factory or TranscriptionEngine
        self._engine: Any | None = None
        self._find_speech = speech_finder
        self._buffer = np.zeros(0, dtype=np.float32)
        self._origin = 0  # amostra da sessão em que o buffer começa
        self._ready = threading.Condition()
        self._closing = False
        self._index = 0
        self._draft = ""  # texto provisório que está na tela
        self._votes: defaultdict[str, float] = defaultdict(float)
        self._heard = 0.0
        self.partial = False
        self.error = ""
        self._worker: threading.Thread | None = None

    def start(self) -> None:
        self._engine = self._engine_factory(self.params)
        # Baixar ou carregar o modelo com a captura aberta descartaria as primeiras falas.
        load = getattr(self._engine, "load", None)
        if load is not None:
            load()
        self._worker = threading.Thread(target=self._consume, name="LocalRTWorker", daemon=True)
        self._worker.start()
        log.info("local_provider_started", model=self.params.model, device=self.params.device)

    def feed_audio(self, samples: np.ndarray) -> None:
        if samples.dtype != np.float32:
            samples = samples.astype(np.float32)
        with self._ready:
            self._buffer = np.concatenate([self._buffer, samples])
            excess = len(self._buffer) - BACKLOG_SEC * SAMPLE_RATE
            if excess > 0:
                self._buffer = self._buffer[excess:]
                self._origin += excess
                if not self.partial:
                    log.warning("local_provider_behind")
                self.partial = True
                self.error = "O computador não acompanha a fala. Use um perfil mais leve."
            self._ready.notify()

    def stop(self) -> None:
        with self._ready:
            self._closing = True
            self._ready.notify()
        if self._worker is not None:
            self._worker.join()
            self._worker = None
        log.info("local_provider_stopped")

    def _consume(self) -> None:
        read_until = 0  # amostra da sessão já transcrita como provisória
        while True:
            with self._ready:
                self._ready.wait_for(
                    lambda until=read_until: (
                        self._closing
                        or self._origin + len(self._buffer) - max(until, self._origin)
                        >= self.chunk_samples
                    )
                )
                audio, origin, closing = self._buffer, self._origin, self._closing
            if not len(audio):
                return
            try:
                done = self._advance(audio, origin, closing)
            except Exception as e:  # noqa: BLE001
                self.partial = True
                self.error = (
                    "Memória da GPU insuficiente. Use um perfil mais leve."
                    if "out of memory" in str(e).lower()
                    else f"O reconhecimento de fala falhou. {e}"
                )
                log.warning("local_transcribe_error", error=str(e))
                done = min(len(audio), MAX_SPEECH_SEC * SAMPLE_RATE)
            read_until = origin + len(audio) if not done else 0
            with self._ready:
                # O excesso pode ter sido descartado enquanto o modelo trabalhava.
                drop = max(0, origin + done - self._origin)
                self._buffer = self._buffer[drop:]
                self._origin += drop

    def _advance(self, audio: np.ndarray, origin: int, closing: bool) -> int:
        """Transcreve o trecho aberto. Retorna quantas amostras foram concluídas."""
        length, limit = len(audio), MAX_SPEECH_SEC * SAMPLE_RATE
        spans = self._find_speech(audio)
        if not spans:
            # Guarda o finalzinho, que pode ser o começo de uma palavra.
            return length if closing else max(0, length - int(0.3 * SAMPLE_RATE))
        minimum = MIN_SPEECH_SEC if self.params.language else LANGUAGE_SEC
        cut = pause_after(spans, length, minimum * SAMPLE_RATE, behind=length > limit)
        if cut is None and length >= limit:
            cut = quietest_point(audio)
        if cut is None and closing:
            cut = length
        start = origin + spans[0][0]
        if cut is None:
            self._emit(self._transcribe(audio), start, origin + length, final=False)
            return 0
        text = self._transcribe(audio[:cut], learn=True) if spans[0][0] < cut else ""
        end = max((end for begin, end in spans if begin < cut), default=cut)
        # Se a leitura final vier vazia, vale o que a pessoa já viu na tela.
        self._emit(text or self._draft, start, origin + min(end, cut), final=True)
        return cut

    def _transcribe(self, audio: np.ndarray, *, learn: bool = False) -> str:
        assert self._engine is not None
        segments, info = self._engine.transcribe(audio)
        text = " ".join(s.text.strip() for s in segments if s.text.strip())
        if learn and text and not self.params.language:
            self._learn_language(info, len(audio) / SAMPLE_RATE)
        return text

    def _learn_language(self, info: dict[str, Any], seconds: float) -> None:
        language, probability = info.get("language"), info.get("language_probability") or 0
        if not language:
            return
        self._votes[language] += probability * seconds
        self._heard += seconds
        if probability >= 0.5 or self._heard >= 3 * LANGUAGE_SEC:
            best = max(self._votes, key=self._votes.__getitem__)
            self.params = self.params.model_copy(update={"language": best})
            self._engine.params = self.params
            log.info("local_language_detected", language=best)

    def _emit(self, text: str, start: int, end: int, *, final: bool) -> None:
        index = self._index
        if final:
            self._draft = ""
            self._index += bool(text)
        elif text:
            self._draft = text
        if not text:
            return
        self.on_event(
            TranscriptEvent(
                session_id=self.session_id,
                provider=self.name,
                index=index,
                start=start / SAMPLE_RATE,
                end=end / SAMPLE_RATE,
                text=text,
                is_partial=not final,
                is_final=final,
            )
        )
