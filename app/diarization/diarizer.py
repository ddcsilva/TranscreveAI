"""Diarizacao opcional via WhisperX/pyannote. Failsafe: ausencia de deps nao quebra."""
from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings
from app.core.logging import get_logger
from app.transcription.schemas import Segment

log = get_logger(__name__)


class DiarizationUnavailableError(RuntimeError):
    """Dependencias de diarizacao ausentes ou token HF nao configurado."""


class Diarizer:
    """Aplica diarizacao em cima de segmentos transcritos.

    Implementacao minima: tenta usar ``whisperx`` se instalado. Caso contrario,
    lanca ``DiarizationUnavailableError`` com mensagem acionavel.
    """

    def apply(
        self, audio_path: Path | str, segments: list[Segment]
    ) -> tuple[list[Segment], list[str]]:
        settings = get_settings()
        token = settings.huggingface_token
        if not token:
            raise DiarizationUnavailableError(
                "Token Hugging Face nao configurado. Defina HUGGINGFACE_TOKEN em .env "
                "e aceite os termos do modelo pyannote/speaker-diarization-3.1."
            )

        try:
            import whisperx  # type: ignore
        except ImportError as e:
            raise DiarizationUnavailableError(
                "WhisperX nao instalado. Rode: pip install -e \".[whisperx,diarization]\""
            ) from e

        log.info("diarization_start", audio=str(audio_path))
        device = settings.device if settings.device != "auto" else "cpu"
        try:
            diarize_model = whisperx.DiarizationPipeline(use_auth_token=token, device=device)
            diarize_segments = diarize_model(str(audio_path))
        except Exception as e:  # noqa: BLE001
            raise DiarizationUnavailableError(f"Falha ao executar diarizacao: {e}") from e

        # Mapeia speaker por sobreposicao temporal simples.
        speakers: set[str] = set()
        updated: list[Segment] = []
        for seg in segments:
            spk = _assign_speaker(seg.start, seg.end, diarize_segments)
            if spk:
                speakers.add(spk)
            updated.append(seg.model_copy(update={"speaker": spk}))

        log.info("diarization_done", n_speakers=len(speakers))
        return updated, sorted(speakers)


def _assign_speaker(start: float, end: float, diarize_segments) -> str | None:  # type: ignore[no-untyped-def]
    """Retorna o speaker com maior sobreposicao no intervalo [start, end]."""
    best_speaker = None
    best_overlap = 0.0
    try:
        for _, row in diarize_segments.iterrows():
            ds = float(row.get("start", 0.0))
            de = float(row.get("end", 0.0))
            ov = max(0.0, min(end, de) - max(start, ds))
            if ov > best_overlap:
                best_overlap = ov
                best_speaker = str(row.get("speaker"))
    except Exception:  # noqa: BLE001
        return None
    return best_speaker
