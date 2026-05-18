"""Engine ASR baseado em faster-whisper. Encapsula chamada e materializacao."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Union

import numpy as np

from app.core.logging import get_logger
from app.transcription.model_manager import get_model_manager
from app.transcription.schemas import Segment, TranscriptionParams, Word

log = get_logger(__name__)

AudioInput = Union[Path, str, np.ndarray]


class TranscriptionEngine:
    """Wrapper em torno de faster_whisper.WhisperModel."""

    def __init__(self, params: TranscriptionParams) -> None:
        self.params = params

    def _load_model(self) -> Any:
        return get_model_manager().get(
            self.params.model, self.params.device, self.params.compute_type
        )

    def transcribe(
        self,
        audio_path: AudioInput,
        *,
        on_progress: Callable[[float, str], None] | None = None,
        on_segment: Callable[[Segment], None] | None = None,
    ) -> tuple[list[Segment], dict[str, Any]]:
        """Executa transcricao. Retorna (segmentos materializados, info).

        Aceita caminho de arquivo (Path/str) ou numpy array float32 mono 16 kHz.
        ``info`` contem ``language``, ``language_probability``, ``duration``.
        """
        model = self._load_model()

        vad_filter = self.params.vad_enabled
        vad_parameters = {"min_silence_duration_ms": 500} if vad_filter else None

        log.info(
            "transcribe_start",
            model=self.params.model,
            device=self.params.device,
            compute_type=self.params.compute_type,
            vad=vad_filter,
            language=self.params.language,
        )

        # faster-whisper aceita str/Path ou np.ndarray diretamente.
        # Converter para str so quando for caminho de arquivo.
        audio_input: Any = audio_path if isinstance(audio_path, np.ndarray) else str(audio_path)

        segments_iter, info = model.transcribe(
            audio_input,
            language=self.params.language,
            task=self.params.task,
            beam_size=self.params.beam_size,
            vad_filter=vad_filter,
            vad_parameters=vad_parameters,
            word_timestamps=self.params.align_words,
        )

        duration = float(getattr(info, "duration", 0.0) or 0.0)
        info_dict: dict[str, Any] = {
            "language": getattr(info, "language", None),
            "language_probability": getattr(info, "language_probability", None),
            "duration": duration,
        }

        materialized: list[Segment] = []
        for raw in segments_iter:  # iteracao = inferencia incremental
            seg = _convert_segment(len(materialized), raw)
            materialized.append(seg)
            if on_segment is not None:
                on_segment(seg)
            if on_progress is not None and duration > 0:
                pct = min(seg.end / duration, 0.999)
                on_progress(pct, f"{seg.end:.1f}s / {duration:.1f}s")

        if on_progress is not None:
            on_progress(1.0, "ok")

        log.info("transcribe_done", n_segments=len(materialized), duration=duration)
        return materialized, info_dict


def _convert_segment(index: int, raw: Any) -> Segment:
    words: list[Word] = []
    raw_words = getattr(raw, "words", None) or []
    for w in raw_words:
        words.append(
            Word(
                start=float(w.start),
                end=float(w.end),
                text=str(w.word),
                probability=float(w.probability) if getattr(w, "probability", None) else None,
            )
        )
    return Segment(
        index=index,
        start=float(raw.start),
        end=float(raw.end),
        text=str(raw.text).strip(),
        avg_logprob=float(raw.avg_logprob) if getattr(raw, "avg_logprob", None) is not None else None,
        no_speech_prob=float(raw.no_speech_prob)
        if getattr(raw, "no_speech_prob", None) is not None
        else None,
        words=words,
    )
