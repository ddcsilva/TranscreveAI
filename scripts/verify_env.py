"""Diagnóstico da instalação sem baixar modelos ou exibir credenciais."""

import importlib
import platform
import shutil
import sqlite3
import sys
from importlib.metadata import PackageNotFoundError, version


def main() -> int:
    print(f"Python {platform.python_version()} · {platform.system()} {platform.machine()}")
    ok = (3, 11) <= sys.version_info[:2] < (3, 13)
    for name in (
        "PySide6.QtWidgets",
        "pydantic_settings",
        "structlog",
        "numpy",
        "faster_whisper",
        "ctranslate2",
        "av",
        "httpx",
    ):
        try:
            module = importlib.import_module(name)
            print(f"OK    {name} {getattr(module, '__version__', '')}")
        except (ImportError, RuntimeError, OSError) as exc:
            ok = False
            print(f"ERRO  {name} · {exc}")
    try:
        import sounddevice

        print(f"OK    sounddevice {sounddevice.__version__}")
    except Exception as exc:
        print(f"AVISO Microfone indisponível · {exc}")
    for tool in ("ffmpeg", "ffprobe"):
        path = shutil.which(tool)
        ok = ok and bool(path)
        print(f"{tool} · {path or 'não encontrado no PATH'}")
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE demo USING fts5(text)")
        print("OK    SQLite FTS5")
    except sqlite3.Error as exc:
        ok = False
        print(f"ERRO  SQLite FTS5 · {exc}")
    finally:
        conn.close()
    print("\nRecursos opcionais")
    from app.core.runtime import detect_cuda

    cuda, _, gpu_name = detect_cuda()
    print(f"CUDA · {gpu_name if cuda else 'indisponível, usando CPU'}")
    for package in (
        "nvidia-cublas-cu12",
        "sherpa-onnx",
        "soundcard",
        "google-genai",
        "deepgram-sdk",
        "groq",
    ):
        try:
            print(f"{package} {version(package)}")
        except PackageNotFoundError:
            print(f"{package} · ausente")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
