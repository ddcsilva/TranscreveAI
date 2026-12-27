"""Deteccao de runtime (CUDA, FFmpeg) e resolucao de device/compute_type."""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, distribution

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


@lru_cache(maxsize=1)
def load_cublas() -> tuple[ctypes.CDLL, ...]:
    """Carrega as bibliotecas do ambiente sem alterar o PATH global."""
    if sys.platform == "linux":
        try:
            package = distribution("nvidia-cublas-cu12")
        except PackageNotFoundError:
            return (ctypes.CDLL("libcublas.so.12"),)
        # A dependência Lt deve estar disponível antes de carregar o cuBLAS.
        return tuple(
            ctypes.CDLL(str(package.locate_file(f"nvidia/cublas/lib/{name}")))
            for name in ("libcublasLt.so.12", "libcublas.so.12")
        )
    if sys.platform == "win32":
        return (ctypes.CDLL("cublas64_12.dll"),)
    raise OSError("Plataforma sem suporte a CUDA")


def _gpu_name() -> str:
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader", "-i", "0"],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        if result.stdout.strip():
            return result.stdout.strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError):
        pass
    return "NVIDIA CUDA"


def detect_cuda() -> tuple[bool, int, str | None]:
    """Confirma dispositivo e biblioteca de inferência, mesmo sem PyTorch."""
    try:
        import ctranslate2

        count = ctranslate2.get_cuda_device_count()
        if count and ctranslate2.get_supported_compute_types("cuda"):
            load_cublas()
            return True, count, _gpu_name()
    except (ImportError, AttributeError, RuntimeError, OSError) as exc:
        log.debug("cuda_probe_failed", error=str(exc))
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
    if preferred == "cpu":
        return "cpu"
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
