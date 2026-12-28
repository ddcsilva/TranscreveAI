"""Cache singleton de WhisperModel (carregar e caro)."""

from __future__ import annotations

import gc
import threading
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING, Any

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.runtime import load_cublas

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

log = get_logger(__name__)

# Depois de faltar memória na GPU, usar a CPU por este tempo antes de tentar de novo.
_GPU_RETRY_SEC = 300


def _is_out_of_memory(exc: BaseException) -> bool:
    return "out of memory" in str(exc).lower()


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
        self._gpu_blocked: dict[ModelKey, float] = {}

    def get(self, name: str, device: str, compute_type: str) -> WhisperModel:
        from faster_whisper import WhisperModel  # import local: pesado

        key = ModelKey(name=name, device=device, compute_type=compute_type)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                return cached
            if monotonic() < self._gpu_blocked.get(key, 0):
                fallback = self._cache.get(ModelKey(name, "cpu", "int8"))
                if fallback is not None:
                    return fallback
            settings = get_settings()
            log.info(
                "loading_whisper_model",
                name=name,
                device=device,
                compute_type=compute_type,
            )
            download_root = str(settings.models_dir) if settings.models_dir else None
            if device == "cuda":
                try:
                    load_cublas()
                except OSError as exc:
                    raise RuntimeError(
                        "cuBLAS indisponível. Instale o extra gpu no Linux ou use CPU."
                    ) from exc

            def load(where: str, precision: str) -> WhisperModel:
                return WhisperModel(
                    name, device=where, compute_type=precision, download_root=download_root
                )

            try:
                model = load(device, compute_type)
            except RuntimeError as exc:
                if device != "cuda" or not _is_out_of_memory(exc):
                    raise
                # Soltar os modelos parados costuma bastar. Quem está em uso mantém o seu.
                log.warning("cuda_oom_freeing_cache", name=name, compute_type=compute_type)
                self._cache = {k: v for k, v in self._cache.items() if k.device != "cuda"}
                gc.collect()
                try:
                    model = load(device, compute_type)
                except RuntimeError as again:
                    if not _is_out_of_memory(again):
                        raise
                    log.warning("cuda_oom_fallback_to_cpu", name=name, compute_type=compute_type)
                    self._gpu_blocked[key] = monotonic() + _GPU_RETRY_SEC
                    cpu_key = ModelKey(name, "cpu", "int8")
                    if cpu_key not in self._cache:
                        self._cache[cpu_key] = load("cpu", "int8")
                    return self._cache[cpu_key]
            self._cache[key] = model
            return model

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._gpu_blocked.clear()


_manager: ModelManager | None = None
_init_lock = threading.Lock()


def get_model_manager() -> ModelManager:
    global _manager
    if _manager is None:
        with _init_lock:
            if _manager is None:  # double-checked locking
                _manager = ModelManager()
    return _manager
