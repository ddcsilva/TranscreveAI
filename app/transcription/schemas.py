"""Modelos de dominio (Pydantic) para transcricao."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SCHEMA_VERSION = 1


class Word(BaseModel):
    start: float
    end: float
    text: str
    probability: float | None = None
    speaker: str | None = None


class Segment(BaseModel):
    index: int
    start: float
    end: float
    text: str
    speaker: str | None = None
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    # compression_ratio: alta compressão (> 2.4) indica texto repetitivo / alucinação
    compression_ratio: float | None = None
    words: list[Word] = Field(default_factory=list)


class MediaInfo(BaseModel):
    path: str
    duration_sec: float | None = None
    sample_rate: int | None = None
    channels: int | None = None
    codec: str | None = None
    size_bytes: int | None = None


class TranscriptionParams(BaseModel):
    # --- Modelo e hardware ---
    model: str = "turbo"  # "turbo" = large-v3-turbo (8x mais rápido que large, qualidade similar)
    device: Literal["cuda", "cpu", "auto"] = "auto"
    compute_type: Literal["auto", "float16", "bfloat16", "int8_float16", "int8", "float32"] = "auto"

    # --- Idioma e tarefa ---
    language: str | None = None
    task: Literal["transcribe", "translate"] = "transcribe"

    # --- VAD ---
    vad_enabled: bool = True
    normalize_loudness: bool = False

    # --- Performance ---
    batch_size: int = 8  # >1 ativa BatchedInferencePipeline (GPU recomendado)
    beam_size: int = 5  # Padrão faster-whisper; openai/whisper usa 1 (pior qualidade)

    # --- Qualidade de transcrição ---
    # Fallback automático: se temperatura 0.0 produzir saída duvidosa, tenta 0.2, 0.4, etc.
    temperature: tuple[float, ...] = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
    # Detecta alucinações por compressão excessiva (texto repetitivo)
    compression_ratio_threshold: float = 2.4
    # Descarta segmentos com log-prob médio muito baixo (ruído puro)
    log_prob_threshold: float = -1.0
    # Limiar de "sem fala" para descartar segmentos de silêncio/ruído
    no_speech_threshold: float = 0.6
    # Usa fim do segmento anterior como prompt do próximo (melhor coerência textual)
    condition_on_previous_text: bool = True
    # Prompt inicial: injeta vocabulário técnico ou contexto para melhorar reconhecimento
    initial_prompt: str | None = None

    # --- Saída ---
    diarize: bool = False
    align_words: bool = False

    @field_validator("compute_type", mode="before")
    @classmethod
    def _normalize_compute_type(cls, v: object) -> object:
        """Converte strings vazias para 'auto' (backward compat com registros legados do DB)."""
        if isinstance(v, str) and not v.strip():
            return "auto"
        return v

    @field_validator("device", mode="before")
    @classmethod
    def _normalize_device(cls, v: object) -> object:
        """Converte strings vazias para 'auto' (backward compat com registros legados do DB)."""
        if isinstance(v, str) and not v.strip():
            return "auto"
        return v


class TranscriptionQuality(BaseModel):
    """Métricas de qualidade agregadas da transcrição. Opcionais — preenchidas pelo engine."""

    avg_logprob: float | None = None  # Confiança média (quanto mais próximo de 0, melhor)
    filtered_segments: int = 0  # Segmentos removidos pelo filtro de qualidade
    vad_speech_ratio: float | None = None  # Proporção de áudio com fala detectada (0-1)
    language_confidence: float | None = None  # Confiança da detecção de idioma (0-1)


class TranscriptionResult(BaseModel):
    schema_version: int = SCHEMA_VERSION
    media: MediaInfo
    params: TranscriptionParams
    language: str | None = None
    language_probability: float | None = None
    duration_sec: float | None = None
    segments: list[Segment] = Field(default_factory=list)
    speakers: list[str] = Field(default_factory=list)
    quality: TranscriptionQuality = Field(default_factory=TranscriptionQuality)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def full_text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments if s.text.strip())
