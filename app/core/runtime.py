"""Deteccao de runtime (CUDA, FFmpeg) e resolucao de device/compute_type."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

from .logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class RuntimeInfo:
    cuda_available: bool
    cuda_device_count: int
    cuda_device_name: str | None
    ffmpeg_path: str | None
    ffprobe_path: str | None

    @property
    def ffmpeg_available(self) -> bool:
        return self.ffmpeg_path is not None and self.ffprobe_path is not None


def detect_cuda() -> tuple[bool, int, str | None]:
    """Detecta CUDA sem importar PyTorch eagerly (PyTorch pode nao estar instalado)."""
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            count = torch.cuda.device_count()
            name = torch.cuda.get_device_name(0) if count else None
            return True, count, name
    except Exception as e:  # noqa: BLE001
        log.debug("torch_cuda_probe_failed", error=str(e))
    return False, 0, None


def detect_ffmpeg() -> tuple[str | None, str | None]:
    return shutil.which("ffmpeg"), shutil.which("ffprobe")


def probe_runtime() -> RuntimeInfo:
    cuda_ok, count, name = detect_cuda()
    ffmpeg, ffprobe = detect_ffmpeg()
    info = RuntimeInfo(
        cuda_available=cuda_ok,
        cuda_device_count=count,
        cuda_device_name=name,
        ffmpeg_path=ffmpeg,
        ffprobe_path=ffprobe,
    )
    log.info(
        "runtime_detected",
        cuda=info.cuda_available,
        cuda_device=info.cuda_device_name,
        ffmpeg=bool(info.ffmpeg_path),
    )
    return info


def resolve_device(preferred: str, runtime: RuntimeInfo | None = None) -> str:
    """Resolve 'auto' para 'cuda' se disponivel, senao 'cpu'."""
    info = runtime or probe_runtime()
    if preferred == "auto":
        return "cuda" if info.cuda_available else "cpu"
    if preferred == "cuda" and not info.cuda_available:
        log.warning("cuda_requested_but_unavailable_falling_back_to_cpu")
        return "cpu"
    return preferred


def resolve_compute_type(preferred: str, device: str) -> str:
    """Escolhe compute_type sensato por device.

    GPU: float16 (default). int8_float16 economiza VRAM.
    CPU: int8 (default).
    """
    if device == "cpu" and preferred in {"float16", "int8_float16", "bfloat16"}:
        return "int8"
    if preferred != "auto":
        return preferred
    return "float16" if device == "cuda" else "int8"


def ffmpeg_version(ffmpeg_path: str) -> str | None:
    try:
        out = subprocess.run(
            [ffmpeg_path, "-version"], capture_output=True, text=True, timeout=5, check=False
        )
        first = out.stdout.splitlines()[0] if out.stdout else ""
        return first or None
    except Exception:  # noqa: BLE001
        return None
