"""Interface para sumarizacao via IA (stub - implementacao futura)."""
from __future__ import annotations

from typing import Protocol

from app.transcription.schemas import TranscriptionResult


class Summarizer(Protocol):
    def summarize(self, result: TranscriptionResult) -> str: ...


class NoopSummarizer:
    """Placeholder ate integracao com modelo (ex.: llama.cpp local, ICA LLM, etc.)."""

    def summarize(self, result: TranscriptionResult) -> str:
        n = len(result.segments)
        return f"[stub] {n} segmentos. Sumarizacao ainda nao implementada."
