"""Camada de providers de transcricao (Local, Deepgram, Groq)."""

from app.providers.base import (
    BatchProvider,
    ProviderCapabilities,
    ProviderError,
    RealtimeProvider,
    TranscriptEvent,
)

__all__ = [
    "BatchProvider",
    "ProviderCapabilities",
    "ProviderError",
    "RealtimeProvider",
    "TranscriptEvent",
]
