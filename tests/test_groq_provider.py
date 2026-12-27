from pathlib import Path

import pytest

from app.providers.base import ProviderError
from app.providers.groq import GroqBatchProvider


class _FakeSeg(dict):
    pass


class _FakeAudio:
    class _T:
        @staticmethod
        def create(file, model, language=None, response_format=None, timestamp_granularities=None):
            class R:
                segments = [
                    {"start": 0.0, "end": 1.0, "text": "primeiro"},
                    {"start": 1.0, "end": 2.0, "text": "segundo"},
                ]

            return R()

    transcriptions = _T()


class _FakeClient:
    audio = _FakeAudio()


def test_groq_batch_returns_events(tmp_path: Path):
    audio = tmp_path / "sample.wav"
    audio.write_bytes(b"fake")
    prov = GroqBatchProvider(api_key=None, client_factory=_FakeClient)
    events = prov.transcribe_file(audio)
    assert len(events) == 2
    assert events[0].text == "primeiro" and events[0].is_final
    assert events[1].start == 1.0


def test_groq_requires_key_when_no_factory(tmp_path: Path):
    prov = GroqBatchProvider(api_key=None)
    with pytest.raises(ProviderError):
        prov.transcribe_file(tmp_path / "x.wav")


def test_groq_blocks_upload_without_consent(tmp_path):
    with pytest.raises(ProviderError, match="allow_cloud"):
        GroqBatchProvider(api_key="fake").transcribe_file(tmp_path / "demo.wav")
