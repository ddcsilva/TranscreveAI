"""Wrappers de FFmpeg/ffprobe."""

from __future__ import annotations

import shutil
import sys

from app.core.logging import get_logger

log = get_logger(__name__)


class FFmpegError(RuntimeError):
    """Erro generico de FFmpeg/ffprobe."""


class FFmpegNotInstalledError(FFmpegError):
    """ffmpeg/ffprobe nao encontrado no PATH."""


def install_hint() -> str:
    """Instrução para o sistema atual, usada em todas as mensagens."""
    if sys.platform == "win32":
        return "No PowerShell, execute: winget install --id Gyan.FFmpeg -e"
    if sys.platform == "darwin":
        return "No terminal, execute: brew install ffmpeg"
    for tool, command in (("dnf", "sudo dnf install ffmpeg"), ("pacman", "sudo pacman -S ffmpeg")):
        if shutil.which(tool):
            return f"No terminal, execute: {command}"
    return "No terminal, execute: sudo apt-get install ffmpeg"


def _require(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise FFmpegNotInstalledError(f"O programa {tool} não foi encontrado. {install_hint()}")
    return path
