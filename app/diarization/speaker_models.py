"""Modelos de speaker (placeholder para enrollment futuro)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SpeakerProfile:
    """Perfil de locutor (futuro: embedding + nome amigavel)."""

    speaker_id: str
    display_name: str | None = None
