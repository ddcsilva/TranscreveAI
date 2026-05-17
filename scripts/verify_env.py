"""Verifica ambiente: Python, FFmpeg, CUDA, dependencias chave."""
from __future__ import annotations

import importlib
import platform
import sys


def _check(mod: str) -> str:
    try:
        m = importlib.import_module(mod)
        v = getattr(m, "__version__", "?")
        return f"OK   {mod} {v}"
    except Exception as e:  # noqa: BLE001
        return f"FAIL {mod}: {e}"


def main() -> int:
    print(f"Python: {sys.version}")
    print(f"Platform: {platform.platform()}")
    print()
    for mod in (
        "PySide6",
        "pydantic",
        "pydantic_settings",
        "structlog",
        "numpy",
        "soundfile",
        "sounddevice",
        "faster_whisper",
        "ctranslate2",
        "torch",
        "whisperx",
        "soundcard",
    ):
        print(_check(mod))

    print()
    # CUDA via torch
    try:
        import torch  # type: ignore

        print(f"torch.cuda.is_available: {torch.cuda.is_available()}")
        if torch.cuda.is_available():
            print(f"torch.cuda.device_count: {torch.cuda.device_count()}")
            print(f"torch.cuda.get_device_name(0): {torch.cuda.get_device_name(0)}")
    except Exception as e:  # noqa: BLE001
        print(f"torch indisponivel: {e}")

    # FFmpeg
    import shutil

    print(f"ffmpeg: {shutil.which('ffmpeg')}")
    print(f"ffprobe: {shutil.which('ffprobe')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
