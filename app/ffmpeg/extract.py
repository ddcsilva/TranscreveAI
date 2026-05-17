"""Extrai audio mono 16 kHz PCM (WAV) - formato canonico para Whisper/Silero."""
from __future__ import annotations

import subprocess
from pathlib import Path

from app.core.logging import get_logger

from . import FFmpegError, _require

log = get_logger(__name__)

TARGET_SAMPLE_RATE = 16000
TARGET_CHANNELS = 1


def extract_to_wav(
    input_path: Path | str,
    output_path: Path | str,
    sample_rate: int = TARGET_SAMPLE_RATE,
    channels: int = TARGET_CHANNELS,
    overwrite: bool = True,
) -> Path:
    """Extrai/normaliza o audio para WAV PCM s16le mono 16 kHz."""
    inp = Path(input_path)
    out = Path(output_path)
    if not inp.exists():
        raise FFmpegError(f"Arquivo de entrada nao existe: {inp}")
    out.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = _require("ffmpeg")
    cmd = [
        ffmpeg,
        "-y" if overwrite else "-n",
        "-i",
        str(inp),
        "-vn",
        "-ac",
        str(channels),
        "-ar",
        str(sample_rate),
        "-acodec",
        "pcm_s16le",
        "-f",
        "wav",
        str(out),
    ]
    log.info("ffmpeg_extract_start", input=str(inp), output=str(out))
    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=3600)
    except subprocess.CalledProcessError as e:
        raise FFmpegError(f"ffmpeg falhou na extracao: {e.stderr[:500]}") from e
    log.info("ffmpeg_extract_done", output=str(out))
    return out
