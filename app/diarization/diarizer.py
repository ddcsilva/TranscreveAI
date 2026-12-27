"""Diarização local com segmentação pyannote e embeddings 3D-Speaker."""

from __future__ import annotations

from itertools import groupby
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.logging import get_logger

if TYPE_CHECKING:
    from app.transcription.schemas import Segment

log = get_logger(__name__)


class DiarizationUnavailableError(RuntimeError):
    """Biblioteca ou pesos da diarização indisponíveis."""


class Diarizer:
    """Associa cada trecho ao falante com maior tempo de fala no intervalo."""

    def apply(
        self, audio_path: Path | str, segments: list[Segment]
    ) -> tuple[list[Segment], list[str]]:
        if not segments:
            return [], []
        try:
            import sherpa_onnx as so
            from faster_whisper.audio import decode_audio
        except ImportError as exc:
            raise DiarizationUnavailableError(
                'Instale a diarização com pip install -e ".[diarization]"'
            ) from exc

        from .models import prepare_models

        segmentation, embedding = prepare_models()
        config = so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(
                pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(segmentation)),
            ),
            embedding=so.SpeakerEmbeddingExtractorConfig(model=str(embedding)),
            clustering=so.FastClusteringConfig(num_clusters=-1, threshold=0.5),
        )
        if not config.validate():
            raise DiarizationUnavailableError("Configuração de diarização inválida.")
        engine = so.OfflineSpeakerDiarization(config)
        audio = decode_audio(str(audio_path), sampling_rate=engine.sample_rate)
        if not audio.size:
            return segments, []
        turns = [
            (item.start, item.end, f"SPEAKER_{item.speaker:02d}")
            for item in engine.process(audio).sort_by_start_time()
        ]

        updated: list[Segment] = []
        for seg in segments:
            relevant = [t for t in turns if t[0] < seg.end and t[1] > seg.start]
            for part in _split_by_speaker(seg, relevant):
                updated.append(part.model_copy(update={"index": len(updated)}))

        speakers = sorted({part.speaker for part in updated if part.speaker})
        log.info("diarization_done", n_speakers=len(speakers))
        return updated, speakers


def _split_by_speaker(seg: Segment, turns: list[tuple[float, float, str]]) -> list[Segment]:
    """Separa trocas de voz dentro de um segmento longo sem perder texto."""
    dominant = _assign_speaker(seg.start, seg.end, turns)
    if not seg.words or "".join(w.text for w in seg.words).strip() != seg.text.strip():
        return [seg.model_copy(update={"speaker": dominant})]

    words = []
    previous = None
    for word in seg.words:
        speaker = _assign_speaker(word.start, word.end, turns) or previous or dominant
        words.append(word.model_copy(update={"speaker": speaker}))
        previous = speaker
    if len({w.speaker for w in words}) == 1:
        return [seg.model_copy(update={"speaker": words[0].speaker, "words": words})]

    parts = []
    for speaker, group in groupby(words, key=lambda w: w.speaker):
        chunk = list(group)
        parts.append(
            seg.model_copy(
                update={
                    "speaker": speaker,
                    "words": chunk,
                    "start": chunk[0].start,
                    "end": chunk[-1].end,
                    "text": "".join(w.text for w in chunk).strip(),
                }
            )
        )
    return parts


def _assign_speaker(start: float, end: float, turns: list[tuple[float, float, str]]) -> str | None:
    """Seleciona o falante com maior tempo de fala no segmento."""
    durations: dict[str, float] = {}
    for left, right, speaker in turns:
        overlap = min(end, right) - max(start, left)
        if overlap > 0:
            durations[speaker] = durations.get(speaker, 0.0) + overlap
    return max(durations, key=durations.__getitem__, default=None)
