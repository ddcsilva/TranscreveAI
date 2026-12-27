"""Servico de VAD. Por padrao delega ao VAD integrado do faster-whisper (Silero embarcado).

Mantemos a abstracao explicita para permitir trocar para silero-vad standalone no futuro
sem alterar o pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class VadConfig:
    enabled: bool = True
    # 500ms era muito agressivo — cortava pausas naturais de fala (respiração, vírgulas).
    # O padrão do faster-whisper é 2000ms (conservador). Mantemos 2000ms para não cortar falas.
    min_silence_ms: int = 2000
    # 200ms não era suficiente para cobrir início/fim de palavras. 400ms é o recomendado.
    speech_pad_ms: int = 400
    # Limiar de detecção do Silero VAD (0-1). 0.5 é o padrão bem calibrado.
    threshold: float = 0.5
    # Duração mínima de fala para não ser filtrada como ruído curto.
    min_speech_duration_ms: int = 250
    # Sem limite de duração máxima de fala por padrão (faster-whisper gerencia chunking interno).
    max_speech_duration_s: float = float("inf")


class VadService:
    """Abstracao de VAD. No MVP, a politica eh aplicada via faster-whisper.

    Se quiser segmentacao standalone via silero-vad, implemente ``segment(audio_np)``
    e injete em pipelines especificos (ex.: tempo real).
    """

    def __init__(self, config: VadConfig | None = None) -> None:
        self.config = config or VadConfig()

    def to_fw_parameters(self) -> dict[str, object] | None:
        """Retorna dict compatível com o argumento `vad_parameters` do faster-whisper.

        Expõe todos os parâmetros suportados pelo Silero VAD v4+ integrado.
        """
        if not self.config.enabled:
            return None
        return {
            "threshold": self.config.threshold,
            "min_speech_duration_ms": self.config.min_speech_duration_ms,
            "min_silence_duration_ms": self.config.min_silence_ms,
            "speech_pad_ms": self.config.speech_pad_ms,
            "max_speech_duration_s": self.config.max_speech_duration_s,
        }
