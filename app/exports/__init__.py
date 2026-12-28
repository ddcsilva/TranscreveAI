"""Exportação de transcrições UTF-8 para texto, dados e legendas."""

from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.transcription.schemas import Segment, TranscriptionResult

from .srt import format_timestamp_srt
from .vtt import format_timestamp_vtt

FORMATS = ("txt", "md", "json", "srt", "vtt")


def _line(segment: Segment) -> str:
    speaker = f"[{segment.speaker}] " if segment.speaker else ""
    return speaker + segment.text.strip()


def _render(result: TranscriptionResult, fmt: str) -> str:
    if fmt == "json":
        return result.model_dump_json(indent=2) + "\n"

    segments = [seg for seg in result.segments if seg.text.strip()]
    if fmt == "txt":
        return "".join(f"{_line(seg)}\n" for seg in segments)
    if fmt == "md":
        lines = ["# Transcrição"]
        for seg in segments:
            speaker = f"**{escape(seg.speaker)}** " if seg.speaker else ""
            lines.append(f"`{format_timestamp_vtt(seg.start)}` {speaker}{escape(seg.text.strip())}")
        return "\n\n".join(lines) + "\n"

    timestamp = format_timestamp_srt if fmt == "srt" else format_timestamp_vtt
    cues = ["WEBVTT\n\n"] if fmt == "vtt" else []
    for number, seg in enumerate(segments, 1):
        start = max(0, seg.start)
        end = max(start + 0.001, seg.end)
        text = " ".join(_line(seg).splitlines())
        # O WebVTT define entidades. No SRT elas aparecem literalmente no vídeo.
        text = escape(text, quote=False) if fmt == "vtt" else text.replace("-->", "->")
        cues.append(f"{number}\n{timestamp(start)} --> {timestamp(end)}\n{text}\n\n")
    return "".join(cues)


def export(result: TranscriptionResult, fmt: str, dest: Path | str) -> Path:
    """Aceita o nome base ou o nome com extensão. Substitui apenas após escrita completa."""
    if fmt not in FORMATS:
        raise ValueError(f"Formato de exportação desconhecido: {fmt}")
    path = Path(dest)
    if path.suffix.lower() != f".{fmt}":
        path = path.with_name(f"{path.name}.{fmt}")
    path.parent.mkdir(parents=True, exist_ok=True)
    content = _render(result, fmt)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as tmp:
            temporary = Path(tmp.name)
            tmp.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def export_all(result: TranscriptionResult, base: Path | str) -> dict[str, Path]:
    return {fmt: export(result, fmt, base) for fmt in FORMATS}
