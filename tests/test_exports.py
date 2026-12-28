from __future__ import annotations

import json
from pathlib import Path

from app.exports import export, export_all
from app.exports.srt import format_timestamp_srt
from app.exports.vtt import format_timestamp_vtt


def test_format_timestamp_srt() -> None:
    assert format_timestamp_srt(0) == "00:00:00,000"
    assert format_timestamp_srt(1.5) == "00:00:01,500"
    assert format_timestamp_srt(3661.123) == "01:01:01,123"
    assert format_timestamp_srt(-1) == "00:00:00,000"


def test_format_timestamp_vtt() -> None:
    assert format_timestamp_vtt(0) == "00:00:00.000"
    assert format_timestamp_vtt(3661.123) == "01:01:01.123"


def test_export_txt(sample_result, tmp_path: Path) -> None:
    out = export(sample_result, "txt", tmp_path / "out.txt")
    content = out.read_text(encoding="utf-8")
    assert "Ola, mundo." in content
    assert "Fim." in content


def test_export_srt(sample_result, tmp_path: Path) -> None:
    out = export(sample_result, "srt", tmp_path / "out.srt")
    content = out.read_text(encoding="utf-8")
    assert "1\n" in content
    assert "00:00:00,000 --> 00:00:03,500" in content
    assert "[SPEAKER_00]" in content


def test_export_vtt(sample_result, tmp_path: Path) -> None:
    out = export(sample_result, "vtt", tmp_path / "out.vtt")
    content = out.read_text(encoding="utf-8")
    assert content.startswith("WEBVTT")
    assert "00:00:00.000 --> 00:00:03.500" in content


def test_export_json(sample_result, tmp_path: Path) -> None:
    out = export(sample_result, "json", tmp_path / "out.json")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["language"] == "pt"
    assert len(data["segments"]) == 3
    assert data["speakers"] == ["SPEAKER_00", "SPEAKER_01"]


def test_export_markdown(sample_result, tmp_path: Path) -> None:
    out = export(sample_result, "md", tmp_path / "out.md")
    content = out.read_text(encoding="utf-8")
    assert "# Transcrição" in content
    assert "**SPEAKER_00**" in content


def test_export_all(sample_result, tmp_path: Path) -> None:
    outputs = export_all(sample_result, tmp_path / "base")
    assert set(outputs.keys()) == {"txt", "md", "json", "srt", "vtt"}
    for p in outputs.values():
        assert p.exists()
        assert p.stat().st_size > 0


def test_caption_boundaries_and_escaping(sample_result, tmp_path):
    assert format_timestamp_srt(3599.9997) == "01:00:00,000"
    assert format_timestamp_vtt(360000) == "100:00:00.000"
    sample_result.segments[0].text = "São Paulo\n\n<teste> & ação"
    out = export(sample_result, "vtt", tmp_path / "áudio.v2")
    assert out.name == "áudio.v2.vtt"
    assert "São Paulo  &lt;teste&gt; &amp; ação" in out.read_text(encoding="utf-8")


def test_unknown_format_does_not_write(sample_result, tmp_path):
    import pytest

    with pytest.raises(ValueError):
        export(sample_result, "../x", tmp_path / "nome")
    assert not list(tmp_path.iterdir())


def test_srt_keeps_plain_characters(sample_result, tmp_path):
    """Reprodutores mostram as entidades HTML do SRT como texto literal."""
    sample_result.segments[0].text = "P&D <ok> --> fim"
    text = export(sample_result, "srt", tmp_path / "a").read_text(encoding="utf-8")
    assert "P&D <ok> -> fim" in text
