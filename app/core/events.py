"""Eventos tipados emitidos pelo pipeline (UI consome via signals)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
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
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass(frozen=True, slots=True)
class LogEvent:
    job_id: str | None
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"]
    message: str
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass(frozen=True, slots=True)
class SegmentEvent:
    job_id: str
    index: int
    start: float
    end: float
    text: str
    speaker: str | None = None
    is_partial: bool = False


@dataclass(frozen=True, slots=True)
class JobStatusEvent:
    job_id: str
    status: JobStatus
    error: str | None = None
    timestamp: datetime = field(default_factory=datetime.utcnow)
