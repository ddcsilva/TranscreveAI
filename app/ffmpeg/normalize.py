"""Normalizacao de volume (loudnorm EBU R128) - opcional, fora do hot path."""
from __future__ import annotations

import subprocess
from pathlib import Path

from app.core.logging import get_logger

from . import FFmpegError, _require

log = get_logger(__name__)


def loudnorm(input_path: Path | str, output_path: Path | str) -> Path:
    """Aplica EBU R128 loudnorm. Util para inputs com volume muito baixo."""
    inp = Path(input_path)
    out = Path(output_path)
    if not inp.exists():
        raise FFmpegError(f"Arquivo nao encontrado: {inp}")
    out.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = _require("ffmpeg")
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(inp),
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-acodec",
        "pcm_s16le",
        str(out),
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=3600)
    except subprocess.CalledProcessError as e:
        raise FFmpegError(f"ffmpeg loudnorm falhou: {e.stderr[:500]}") from e
    return out
