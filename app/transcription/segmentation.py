"""Servico de VAD. Por padrao delega ao VAD integrado do faster-whisper (Silero embarcado).

Mantemos a abstracao explicita para permitir trocar para silero-vad standalone no futuro
sem alterar o pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class VadConfig:
    enabled: bool = True
    min_silence_ms: int = 500
    speech_pad_ms: int = 200


class VadService:
    """Abstracao de VAD. No MVP, a politica eh aplicada via faster-whisper.

    Se quiser segmentacao standalone via silero-vad, implemente ``segment(audio_np)``
    e injete em pipelines especificos (ex.: tempo real).
    """

    def __init__(self, config: VadConfig | None = None) -> None:
        self.config = config or VadConfig()

    def to_fw_parameters(self) -> dict[str, int] | None:
        if not self.config.enabled:
            return None
        return {
            "min_silence_duration_ms": self.config.min_silence_ms,
            "speech_pad_ms": self.config.speech_pad_ms,
        }
