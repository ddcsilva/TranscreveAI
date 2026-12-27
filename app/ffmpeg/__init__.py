"""Wrappers de FFmpeg/ffprobe."""

from __future__ import annotations

import shutil

from app.core.logging import get_logger

log = get_logger(__name__)


class FFmpegError(RuntimeError):
    """Erro generico de FFmpeg/ffprobe."""


class FFmpegNotInstalledError(FFmpegError):
    """ffmpeg/ffprobe nao encontrado no PATH."""


def _require(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise FFmpegNotInstalledError(
            f"'{tool}' nao encontrado no PATH. Instale FFmpeg (https://ffmpeg.org)."
        )
    return path
