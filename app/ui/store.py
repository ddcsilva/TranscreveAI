"""Ajustes compartilhados entre as páginas, com gravação imediata."""

from __future__ import annotations

from contextlib import closing
from typing import Any

from PySide6.QtCore import QObject, Signal

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.runtime import RuntimeInfo, resolve_compute_type, resolve_device
from app.database.connection import get_connection
from app.settings.preferences import InterfacePreferences
from app.transcription.schemas import TranscriptionParams

log = get_logger(__name__)


class Store(QObject):
    changed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = get_settings()
        self._defaults: dict[str, Any] = {
            "theme": "system",
            "model": self.settings.model,
            "language": self.settings.language or "",
            "device": self.settings.device,
            "compute_type": self.settings.compute_type,
            "batch_size": self.settings.batch_size,
            "beam_size": 5,
            "task": "transcribe",
            "vad_enabled": self.settings.vad_enabled,
            "normalize_loudness": False,
            "align_words": False,
            "diarize": False,
            "auto_insights": self.settings.auto_insights,
            "default_profile": self.settings.default_profile,
            "source": "mic",
        }
        with closing(get_connection()) as conn:
            self.prefs = InterfacePreferences.load(conn)

    def get(self, name: str) -> Any:
        return self.prefs.resolve(name, self._defaults[name])

    def set(self, name: str, value: Any) -> None:
        if value == self.get(name):
            return
        # Voltar ao padrão apaga a escolha, para acompanhar o .env dali em diante.
        same = name != "theme" and value == self._defaults[name]
        setattr(self.prefs, name, None if same else value)
        self._save()
        self.changed.emit(name)

    def reset(self) -> None:
        self.prefs = InterfacePreferences()
        self._save()
        for name in self._defaults:
            self.changed.emit(name)

    def _save(self) -> None:
        try:
            with closing(get_connection()) as conn:
                self.prefs.save(conn)
        except Exception as exc:  # noqa: BLE001
            log.warning("preferences_not_saved", error=str(exc))

    def params(self, runtime: RuntimeInfo) -> TranscriptionParams:
        device = resolve_device(self.get("device"), runtime)
        return TranscriptionParams(
            model=self.get("model"),
            device=device,  # type: ignore[arg-type]
            compute_type=resolve_compute_type(self.get("compute_type"), device),  # type: ignore[arg-type]
            language=self.get("language") or None,
            task=self.get("task"),
            vad_enabled=self.get("vad_enabled"),
            normalize_loudness=self.get("normalize_loudness"),
            diarize=self.get("diarize"),
            align_words=self.get("align_words"),
            batch_size=self.get("batch_size"),
            beam_size=self.get("beam_size"),
        )
