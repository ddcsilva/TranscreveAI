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


def test_loudnorm_preserves_non_silent_signal(tmp_path):
    import wave

    import numpy as np
    from faster_whisper.audio import decode_audio

    from app.ffmpeg.extract import extract_to_wav

    source = tmp_path / "pulse.wav"
    signal = np.sin(2 * np.pi * 370 * np.arange(16000) / 16000)
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", ""))
        audio.writeframes((signal * 2000).astype("<i2").tobytes())
    result = extract_to_wav(source, tmp_path / "result.wav", normalize_loudness=True)
    decoded = decode_audio(str(result))
    assert decoded.shape == signal.shape
    assert np.corrcoef(signal, decoded)[0, 1] > 0.99
    assert 0.08 < np.max(abs(decoded)) < 1


def test_media_without_audio_has_a_clear_message(tmp_path):
    import subprocess

    from app.ffmpeg import FFmpegError

    video = tmp_path / "mudo.mp4"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=16x16:d=1", video],
        check=True,
        timeout=15,
    )
    with pytest.raises(FFmpegError, match="não tem faixa de áudio"):
        probe(video)


def test_extraction_error_skips_ffmpeg_banner(tmp_path):
    from app.ffmpeg import FFmpegError
    from app.ffmpeg.extract import extract_to_wav

    broken = tmp_path / "quebrado.mp3"
    broken.write_bytes(b"isto nao e audio" * 50)
    with pytest.raises(FFmpegError) as error:
        extract_to_wav(broken, tmp_path / "out.wav")
    assert "configuration:" not in str(error.value)
