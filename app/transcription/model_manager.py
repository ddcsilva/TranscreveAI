"""Cache singleton de WhisperModel (carregar e caro)."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.core.config import get_settings
from app.core.logging import get_logger

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

log = get_logger(__name__)


@dataclass(frozen=True)
class ModelKey:
    name: str
    device: str
    compute_type: str


class ModelManager:
    """Mantem um cache simples de WhisperModel por (name, device, compute_type)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[ModelKey, Any] = {}

    def get(self, name: str, device: str, compute_type: str) -> WhisperModel:
        from faster_whisper import WhisperModel  # import local: pesado

        key = ModelKey(name=name, device=device, compute_type=compute_type)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                return cached
            settings = get_settings()
            log.info(
                "loading_whisper_model",
                name=name,
                device=device,
                compute_type=compute_type,
            )
            download_root = str(settings.models_dir) if settings.models_dir else None
            model = WhisperModel(
                name,
                device=device,
                compute_type=compute_type,
                download_root=download_root,
            )
            self._cache[key] = model
            return model

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


_manager: ModelManager | None = None
_init_lock = threading.Lock()


def get_model_manager() -> ModelManager:
    global _manager
    if _manager is None:
        with _init_lock:
            if _manager is None:  # double-checked locking
                _manager = ModelManager()
    return _manager
