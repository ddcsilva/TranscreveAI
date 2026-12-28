"""ffprobe: extrai metadados de midia."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from app.core.logging import get_logger
from app.transcription.schemas import MediaInfo

from . import FFmpegError, _require

log = get_logger(__name__)


def probe(media_path: Path | str) -> MediaInfo:
    """Roda ffprobe e retorna MediaInfo. Lanca FFmpegError em falha."""
    path = Path(media_path)
    if not path.is_file():
        raise FFmpegError(f"Arquivo não encontrado: {path}")

    ffprobe = _require("ffprobe")
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-protocol_whitelist",
        "file",
        str(path.resolve()),
    ]
    try:
        out = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace", check=True, timeout=60
        )
    except subprocess.TimeoutExpired as e:
        raise FFmpegError("A leitura do arquivo demorou demais. Verifique o disco.") from e
    except subprocess.CalledProcessError as e:
        detail = (e.stderr or "").strip()[-300:]
        raise FFmpegError(f"Não foi possível ler este arquivo de mídia. {detail}") from e

    data = json.loads(out.stdout or "{}")
    fmt = data.get("format", {})
    audio_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None
    )
    if audio_stream is None:
        raise FFmpegError("Este arquivo não tem faixa de áudio.")

    duration = None
    try:
        duration = float(fmt.get("duration")) if fmt.get("duration") else None
    except ValueError:
        duration = None

    size = None
    try:
        size = int(fmt.get("size")) if fmt.get("size") else None
    except ValueError:
        size = None

    try:
        sr = int(audio_stream.get("sample_rate")) if audio_stream.get("sample_rate") else None
    except ValueError:
        sr = None
    try:
        ch = int(audio_stream.get("channels")) if audio_stream.get("channels") else None
    except ValueError:
        ch = None
    codec = audio_stream.get("codec_name")

    return MediaInfo(
        path=str(path),
        duration_sec=duration,
        sample_rate=sr,
        channels=ch,
        codec=codec,
        size_bytes=size,
    )
