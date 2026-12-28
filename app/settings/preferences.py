"""Escolhas feitas na tela, guardadas no banco.

O ``.env`` continua sendo a origem dos padrões. Só o que a pessoa mudou fica salvo aqui.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_KEY = "interface"


class InterfacePreferences(BaseModel):
    """``None`` significa que a pessoa não mudou o padrão."""

    model_config = ConfigDict(extra="ignore", validate_assignment=True)

    theme: Literal["system", "light", "dark"] = "system"

    # Transcrição de arquivos
    model: str | None = None
    language: str | None = None  # "" = detectar
    device: Literal["auto", "cuda", "cpu"] | None = None
    compute_type: Literal["auto", "float16", "int8_float16", "int8", "float32"] | None = None
    batch_size: int | None = Field(default=None, ge=1, le=64)
    beam_size: int | None = Field(default=None, ge=1, le=10)
    task: Literal["transcribe", "translate"] | None = None
    vad_enabled: bool | None = None
    normalize_loudness: bool | None = None
    align_words: bool | None = None
    diarize: bool | None = None
    auto_insights: bool | None = None

    # Gravação
    default_profile: (
        Literal["economy", "balanced", "ultra_realtime", "premium_accuracy", "offline_safe"] | None
    ) = None
    source: Literal["mic", "loopback", "mix"] | None = None

    def resolve(self, name: str, default: Any) -> Any:
        value = getattr(self, name)
        return default if value is None else value

    @classmethod
    def load(cls, conn: sqlite3.Connection) -> InterfacePreferences:
        """Uma entrada inválida perde só o próprio valor. O resto é mantido."""
        row = conn.execute("SELECT value FROM settings WHERE key=?", (_KEY,)).fetchone()
        try:
            data = json.loads(row[0]) if row else {}
        except json.JSONDecodeError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        try:
            return cls(**data)
        except ValidationError as exc:
            invalid = {error["loc"][0] for error in exc.errors()}
            return cls(**{k: v for k, v in data.items() if k not in invalid})

    def save(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO settings VALUES(?,?)",
            (_KEY, self.model_dump_json(exclude_defaults=True)),
        )
