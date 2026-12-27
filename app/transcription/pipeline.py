"""Pipeline offline ponta-a-ponta: probe -> extract -> transcribe -> (diarize) -> result."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import get_settings
from app.core.events import ProgressEvent, SegmentEvent
from app.core.logging import get_logger
from app.diarization.diarizer import Diarizer
from app.ffmpeg.extract import extract_to_wav
from app.ffmpeg.probe import probe
from app.transcription.engine import TranscriptionEngine
from app.transcription.schemas import (
    MediaInfo,
    Segment,
    TranscriptionParams,
    TranscriptionResult,
)

log = get_logger(__name__)

ProgressCb = Callable[[ProgressEvent], None]
SegmentCb = Callable[[SegmentEvent], None]
CancelCheck = Callable[[], bool]


class CancelledError(RuntimeError):
    """Job cancelado pelo usuario."""


class OfflinePipeline:
    """Pipeline offline para um arquivo. Stateless: recriar por job."""

    def __init__(self, params: TranscriptionParams) -> None:
        self.params = params

    def run(
        self,
        job_id: str,
        media_path: Path | str,
        *,
        on_progress: ProgressCb | None = None,
        on_segment: SegmentCb | None = None,
        is_cancelled: CancelCheck | None = None,
    ) -> TranscriptionResult:
        settings = get_settings()

        def _emit(stage: str, pct: float, msg: str = "") -> None:
            if on_progress is not None:
                on_progress(ProgressEvent(job_id=job_id, stage=stage, progress=pct, message=msg))  # type: ignore[arg-type]

        def _check_cancel() -> None:
            if is_cancelled is not None and is_cancelled():
                raise CancelledError("cancelled")

        _check_cancel()
        _emit("probing", 0.02, "ffprobe")
        media: MediaInfo = probe(media_path)
        _check_cancel()

        def _seg_cb(seg: Segment) -> None:
            if on_segment is not None:
                on_segment(
                    SegmentEvent(
                        job_id=job_id,
                        index=seg.index,
                        start=seg.start,
                        end=seg.end,
                        text=seg.text,
                        speaker=seg.speaker,
                    )
                )
            if is_cancelled is not None and is_cancelled():
                raise CancelledError("cancelled")

        def _trans_progress(pct: float, msg: str) -> None:
            # Mapeia transcricao para 15%..85% do total
            mapped = 0.15 + pct * 0.70
            _emit("transcribing", mapped, msg)

        with TemporaryDirectory(dir=settings.tmp_dir) as tmp:
            tmp_wav = Path(tmp) / "audio.wav"
            _emit("extracting_audio", 0.10, "extração FFmpeg")
            extract_to_wav(media_path, tmp_wav, normalize_loudness=self.params.normalize_loudness)
            _check_cancel()
            # Os tempos das palavras permitem separar vozes em lotes do Whisper.
            params = self.params
            if params.diarize and not params.align_words:
                params = params.model_copy(update={"align_words": True})
            engine = TranscriptionEngine(params)
            _emit("transcribing", 0.15, "iniciando faster-whisper")
            segments, info = engine.transcribe(
                tmp_wav,
                on_progress=_trans_progress,
                on_segment=None if self.params.diarize else _seg_cb,
                is_cancelled=is_cancelled,
            )
            _check_cancel()

            # Diarizacao opcional — falha nao interrompe o pipeline (degradacao graceful)
            speakers: list[str] = []
            if self.params.diarize:
                _emit("diarizing", 0.88, "diarizacao opcional")
                diarizer = Diarizer()
                try:
                    segments, speakers = diarizer.apply(tmp_wav, segments)
                except Exception as e:  # noqa: BLE001
                    log.warning("diarization_failed_continuing_without", error=type(e).__name__)
                    _emit("diarizing", 0.93, "Diarização indisponível. Continuando sem falantes.")
                for segment in segments:
                    if not self.params.align_words:
                        segment.words = []
                    _seg_cb(segment)
            _check_cancel()

        _emit("persisting", 0.97, "montando resultado")
        result = TranscriptionResult(
            media=media,
            params=self.params,
            language=info.get("language"),
            language_probability=info.get("language_probability"),
            duration_sec=info.get("duration") or media.duration_sec,
            segments=segments,
            speakers=speakers,
        )

        _emit("done", 1.0, "concluido")
        return result
