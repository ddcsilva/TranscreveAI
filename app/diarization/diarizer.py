"""Diarizacao opcional via pyannote.audio. Failsafe: ausencia de deps nao quebra."""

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

    Usa o modelo local Community-1 e atribui o falante com maior sobreposição.
    """

    def apply(
        self, audio_path: Path | str, segments: list[Segment]
    ) -> tuple[list[Segment], list[str]]:
        settings = get_settings()
        token = settings.huggingface_token
        if not token:
            raise DiarizationUnavailableError(
                "Token Hugging Face nao configurado. Defina HUGGINGFACE_TOKEN em .env "
                "e aceite os termos do modelo pyannote/speaker-diarization-community-1."
            )

        try:
            import torch
            from pyannote.audio import Pipeline
        except ImportError as e:
            raise DiarizationUnavailableError(
                'Instale a diarização com pip install -e ".[diarization]"'
            ) from e

        try:
            model = Pipeline.from_pretrained(
                "pyannote/speaker-diarization-community-1", token=token
            )
            if settings.device != "cpu" and torch.cuda.is_available():
                model.to(torch.device("cuda"))
            output = model(str(audio_path))
            turns = [
                (turn.start, turn.end, speaker)
                for turn, _, speaker in output.speaker_diarization.itertracks(yield_label=True)
            ]
        except Exception as e:
            raise DiarizationUnavailableError(
                "Falha na diarização. Verifique o acesso ao modelo e o dispositivo."
            ) from e

        # Mapeia speaker por sobreposicao temporal simples.
        speakers: set[str] = set()
        updated: list[Segment] = []
        for seg in segments:
            spk = _assign_speaker(seg.start, seg.end, turns)
            if spk:
                speakers.add(spk)
            updated.append(seg.model_copy(update={"speaker": spk}))

        log.info("diarization_done", n_speakers=len(speakers))
        return updated, sorted(speakers)


def _assign_speaker(start: float, end: float, turns: list[tuple[float, float, str]]) -> str | None:
    """Seleciona o falante com maior tempo de fala no segmento."""
    durations: dict[str, float] = {}
    for left, right, speaker in turns:
        overlap = min(end, right) - max(start, left)
        if overlap > 0:
            durations[speaker] = durations.get(speaker, 0.0) + overlap
    return max(durations, key=durations.__getitem__, default=None)
