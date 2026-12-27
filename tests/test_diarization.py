"""A diarização não exige pesos reais nem acesso à rede nos testes."""

from __future__ import annotations

import hashlib
import io
import sys
import tarfile
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import numpy as np
import pytest

from app.diarization import Diarizer, models
from app.transcription.schemas import Segment


def test_empty_transcript_skips_models(monkeypatch):
    monkeypatch.setattr(models, "prepare_models", lambda: pytest.fail("download inesperado"))
    assert Diarizer().apply("empty.wav", []) == ([], [])


def test_diarization_maps_speakers_by_overlap(monkeypatch):
    sherpa = MagicMock()
    engine = sherpa.OfflineSpeakerDiarization.return_value
    engine.sample_rate = 16000
    engine.process.return_value.sort_by_start_time.return_value = [
        SimpleNamespace(start=0, end=1, speaker=0),
        SimpleNamespace(start=1, end=4, speaker=1),
    ]
    monkeypatch.setitem(sys.modules, "sherpa_onnx", sherpa)
    monkeypatch.setattr(models, "prepare_models", lambda: ("seg.onnx", "emb.onnx"))
    monkeypatch.setattr("faster_whisper.audio.decode_audio", lambda *a, **kw: np.ones(64000))
    segments = [
        Segment(index=0, start=0, end=0.9, text="Um"),
        Segment(index=1, start=0.9, end=4, text="Dois"),
        Segment(index=2, start=5, end=6, text="Três"),
    ]
    updated, speakers = Diarizer().apply("demo.wav", segments)
    assert speakers == ["SPEAKER_00", "SPEAKER_01"]
    assert [s.speaker for s in updated] == [*speakers, None]
    assert all(s.speaker is None for s in segments)


def test_model_cache_verifies_hashes_and_preserves_license(monkeypatch, tmp_path):
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:bz2") as bundle:
        for name, data in (("model.onnx", b"seg"), ("LICENSE", b"MIT")):
            item = tarfile.TarInfo(f"{models._SEGMENTATION}/{name}")
            item.size = len(data)
            bundle.addfile(item, io.BytesIO(data))
    for attr, data in [
        ("_ARCHIVE_SHA", archive.getvalue()),
        ("_MODEL_SHA", b"seg"),
        ("_EMBEDDING_SHA", b"emb"),
    ]:
        monkeypatch.setattr(models, attr, hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(models, "get_settings", lambda: SimpleNamespace(models_dir=tmp_path))
    downloads = []

    def stream(method, url, **kwargs):
        downloads.append(url)
        data = archive.getvalue() if url.endswith("bz2") else b"emb"
        response = httpx.Response(200, content=data, request=httpx.Request(method, url))
        return MagicMock(__enter__=MagicMock(return_value=response))

    monkeypatch.setattr(httpx, "stream", stream)
    seg, emb = models.prepare_models()
    assert seg.read_bytes() == b"seg"
    assert (seg.parent / "LICENSE-pyannote").read_bytes() == b"MIT"
    assert models.prepare_models() == (seg, emb)
    assert len(downloads) == 2
    emb.write_bytes(b"invalid")
    models.prepare_models()
    assert len(downloads) == 3
    assert emb.read_bytes() == b"emb"
    monkeypatch.setattr(models, "_EMBEDDING_SHA", "invalid")
    with pytest.raises(ValueError, match="SHA-256"):
        models.prepare_models()
    assert emb.read_bytes() == b"emb"


def test_word_timestamps_split_a_batched_segment():
    from app.diarization.diarizer import _split_by_speaker
    from app.transcription.schemas import Word

    seg = Segment(
        index=0,
        start=0,
        end=5,
        text="Olá! Bom dia.",
        words=[
            Word(start=0, end=1, text=" Olá!"),
            Word(start=2, end=3, text=" Bom"),
            Word(start=3, end=4, text=" dia."),
        ],
    )
    parts = _split_by_speaker(seg, [(0, 1, "A"), (2, 5, "B")])
    assert [(p.speaker, p.text, p.start, p.end) for p in parts] == [
        ("A", "Olá!", 0, 1),
        ("B", "Bom dia.", 2, 4),
    ]
    assert [w.speaker for p in parts for w in p.words] == ["A", "B", "B"]
    assert seg.words[0].speaker is None


@pytest.mark.parametrize("unavailable", [True, False])
def test_pipeline_delivers_final_events_without_saving_internal_timestamps(
    unavailable, tmp_path, monkeypatch
):
    from app.transcription import pipeline
    from app.transcription.schemas import MediaInfo, TranscriptionParams, Word

    monkeypatch.setattr(pipeline, "get_settings", lambda: SimpleNamespace(tmp_dir=tmp_path))
    monkeypatch.setattr(pipeline, "probe", lambda _: MediaInfo(path="demo.wav"))
    monkeypatch.setattr(pipeline, "extract_to_wav", MagicMock())
    seg = Segment(index=0, start=0, end=1, text="Oi", words=[Word(start=0, end=1, text="Oi")])
    engine = MagicMock()
    engine.return_value.transcribe.return_value = ([seg], {})
    monkeypatch.setattr(pipeline, "TranscriptionEngine", engine)
    diarize = MagicMock(return_value=([seg.model_copy(update={"speaker": "A"})], ["A"]))
    if unavailable:
        diarize.side_effect = OSError("offline")
    monkeypatch.setattr(Diarizer, "apply", diarize)
    events = []
    result = pipeline.OfflinePipeline(TranscriptionParams(diarize=True)).run(
        "job", "demo.wav", on_segment=events.append
    )
    assert engine.call_args.args[0].align_words
    assert engine.return_value.transcribe.call_args.kwargs["on_segment"] is None
    assert not result.params.align_words and not result.segments[0].words
    assert [ev.text for ev in events] == ["Oi"]
    assert events[0].speaker == (None if unavailable else "A")
