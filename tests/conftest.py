"""Fixtures compartilhadas para testes."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.transcription.schemas import (
    MediaInfo,
    Segment,
    TranscriptionParams,
    TranscriptionResult,
    Word,
)


@pytest.fixture()
def sample_result() -> TranscriptionResult:
    media = MediaInfo(
        path="/tmp/example.mp4",
        duration_sec=12.5,
        sample_rate=16000,
        channels=1,
        codec="aac",
        size_bytes=1024,
    )
    params = TranscriptionParams(
        model="small",
        device="cpu",
        compute_type="int8",
        language="pt",
        diarize=False,
    )
    segments = [
        Segment(
            index=0,
            start=0.0,
            end=3.5,
            text="Ola, mundo.",
            speaker="SPEAKER_00",
            words=[Word(start=0.0, end=0.5, text="Ola,", probability=0.95)],
        ),
        Segment(
            index=1,
            start=3.5,
            end=7.2,
            text="Esta e uma transcricao de exemplo.",
            speaker="SPEAKER_01",
        ),
        Segment(
            index=2,
            start=7.2,
            end=12.5,
            text="Fim.",
            speaker="SPEAKER_00",
        ),
    ]
    return TranscriptionResult(
        media=media,
        params=params,
        language="pt",
        language_probability=0.99,
        duration_sec=12.5,
        segments=segments,
        speakers=["SPEAKER_00", "SPEAKER_01"],
    )


@pytest.fixture()
def tmp_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test.sqlite3"
