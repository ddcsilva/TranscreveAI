"""Eventos tipados emitidos pelo pipeline (UI consome via signals)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Literal


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


PipelineStage = Literal[
    "queued",
    "probing",
    "extracting_audio",
    "vad",
    "transcribing",
    "aligning",
    "diarizing",
    "exporting",
    "persisting",
    "done",
]


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    job_id: str
    stage: PipelineStage
    progress: float  # 0.0 a 1.0
    message: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True, slots=True)
class LogEvent:
    job_id: str | None
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"]
    message: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True, slots=True)
class SegmentEvent:
    """Evento de segmento transcrito (offline ou realtime).

    Campos novos sao opcionais para preservar compatibilidade com o pipeline offline:
    - ``provider``: identificador do provider que emitiu (ex.: ``"local"``, ``"deepgram"``).
    - ``is_final``: ``True`` quando o texto e definitivo; complementa ``is_partial``.
    - ``revision``: contador monotonico de revisoes do mesmo ``index`` (UI atualiza in-place).
    - ``confidence``: 0.0..1.0 quando o provider expoe.
    """

    job_id: str
    index: int
    start: float
    end: float
    text: str
    speaker: str | None = None
    is_partial: bool = False
    provider: str | None = None
    is_final: bool = False
    revision: int = 0
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class JobStatusEvent:
    job_id: str
    status: JobStatus
    error: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


# ── Semantic / Insights events ───────────────────────────────────────────────

InsightStage = Literal[
    "chunking",
    "summarizing_chunks",
    "merging",
    "finalizing",
    "extracting_topics",       # Fase 3
    "extracting_highlights",   # Fase 3
    "done",
]


@dataclass(frozen=True, slots=True)
class InsightProgressEvent:
    """Emitido pelo pipeline semântico a cada avanço de estágio."""

    session_id: str
    source_type: Literal["batch", "realtime"]
    stage: InsightStage
    progress: float  # 0.0 a 1.0
    message: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True, slots=True)
class InsightsReadyEvent:
    """Emitido quando todos os insights de uma sessão estão prontos e persistidos."""

    session_id: str
    source_type: Literal["batch", "realtime"]
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
