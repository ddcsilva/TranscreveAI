from __future__ import annotations

from pathlib import Path

import pytest

from app.ffmpeg.probe import probe


def test_probe_missing_file_raises(tmp_path: Path) -> None:
    from app.ffmpeg import FFmpegError

    with pytest.raises(FFmpegError):
        probe(tmp_path / "nao-existe.mp4")


def test_ffmpeg_to_whisper_decoder(tmp_path):
    import wave

    from faster_whisper.audio import decode_audio

    from app.ffmpeg.extract import extract_to_wav

    source = tmp_path / "áudio de teste.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((2, 2, 8000, 0, "NONE", ""))
        audio.writeframes(bytes(8000 * 4))
    assert probe(source).channels == 2
    target = extract_to_wav(source, tmp_path / "converted.wav", normalize_loudness=True)
    assert probe(target).sample_rate == 16000
    samples = decode_audio(str(target))
    assert samples.shape == (16000,)
    assert not samples.any()
