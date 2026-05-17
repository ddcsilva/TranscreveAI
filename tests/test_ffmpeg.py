from __future__ import annotations

from pathlib import Path

import pytest

from app.ffmpeg import FFmpegNotInstalledError
from app.ffmpeg.probe import probe


def test_probe_missing_file_raises(tmp_path: Path) -> None:
    from app.ffmpeg import FFmpegError

    with pytest.raises(FFmpegError):
        probe(tmp_path / "nao-existe.mp4")
