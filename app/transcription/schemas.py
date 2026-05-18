"""Modelos de dominio (Pydantic) para transcricao."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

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
    words: list[Word] = Field(default_factory=list)


class MediaInfo(BaseModel):
    path: str
    duration_sec: float | None = None
    sample_rate: int | None = None
    channels: int | None = None
    codec: str | None = None
    size_bytes: int | None = None


class TranscriptionParams(BaseModel):
    model: str = "large-v3"
    device: Literal["cuda", "cpu"] = "cpu"
    compute_type: str = "int8"
    language: str | None = None
    task: Literal["transcribe", "translate"] = "transcribe"
    vad_enabled: bool = True
    batch_size: int = 8
    beam_size: int = 5
    diarize: bool = False
    align_words: bool = False


class TranscriptionResult(BaseModel):
    schema_version: int = SCHEMA_VERSION
    media: MediaInfo
    params: TranscriptionParams
    language: str | None = None
    language_probability: float | None = None
    duration_sec: float | None = None
    segments: list[Segment] = Field(default_factory=list)
    speakers: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def full_text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments if s.text.strip())
