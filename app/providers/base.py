"""Contratos base de providers de transcricao."""

from __future__ import annotations

import abc
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(frozen=True, slots=True)
class TranscriptEvent:
    """Evento de transcricao emitido por um RealtimeProvider.

    - `index`: identificador estavel do segmento; multiplas revisoes compartilham o mesmo index.
    - `revision`: contador monotonico de atualizacoes do mesmo `index`.
    - `is_partial`: texto provisorio (em formacao); pode ser substituido por uma nova revisao.
    - `is_final`: texto definitivo; UI/persistencia podem consolidar.
    """

    session_id: str
    provider: str
    index: int
    start: float
    end: float
    text: str
    is_partial: bool = False
    is_final: bool = False
    revision: int = 0
    confidence: float | None = None
    speaker: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    supports_realtime: bool = False
    supports_batch: bool = False
    supports_diarization: bool = False
    supports_word_timestamps: bool = False
    requires_network: bool = False
    requires_api_key: bool = False


class ProviderError(RuntimeError):
    """Erro acionavel emitido por providers (API key ausente, rede, etc.)."""


EventCallback = Callable[[TranscriptEvent], None]
AudioCallback = Callable[[np.ndarray], None]


class RealtimeProvider(abc.ABC):
    """Provider de streaming realtime.

    Contrato:
    - `start()` inicializa recursos (modelo, conexao, etc.).
    - `feed_audio(samples)` recebe audio mono float32 16kHz a qualquer cadencia.
    - O provider emite `TranscriptEvent` via `on_event` (passado no construtor).
    - `stop()` libera recursos e drena eventos pendentes.
    """

    name: str = "abstract"
    capabilities: ProviderCapabilities = ProviderCapabilities()

    def __init__(self, session_id: str, on_event: EventCallback) -> None:
        self.session_id = session_id
        self.on_event = on_event

    @abc.abstractmethod
    def start(self) -> None: ...

    @abc.abstractmethod
    def feed_audio(self, samples: np.ndarray) -> None: ...

    @abc.abstractmethod
    def stop(self) -> None: ...


class BatchProvider(abc.ABC):
    """Provider para transcricao batch (refinamento offline ou cloud)."""

    name: str = "abstract"
    capabilities: ProviderCapabilities = ProviderCapabilities()

    @abc.abstractmethod
    def transcribe_file(
        self,
        audio_path: Path | str,
        *,
        language: str | None = None,
    ) -> list[TranscriptEvent]: ...
