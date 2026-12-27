"""GroqBatchProvider: transcricao batch via Groq Whisper.

Util para refinamento pos-sessao (audio gravado completo). Nao oferece streaming.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.logging import get_logger
from app.providers.base import (
    BatchProvider,
    ProviderCapabilities,
    ProviderError,
    TranscriptEvent,
)

log = get_logger(__name__)


class GroqBatchProvider(BatchProvider):
    name = "groq"
    capabilities = ProviderCapabilities(
        supports_realtime=False,
        supports_batch=True,
        supports_diarization=False,
        supports_word_timestamps=True,
        requires_network=True,
        requires_api_key=True,
    )

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "whisper-large-v3-turbo",
        client_factory: Any | None = None,
        allow_cloud: bool = False,
    ) -> None:
        self._allow_cloud = allow_cloud
        self._api_key = api_key
        self._model = model
        self._client_factory = client_factory

    def _client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory()
        if not self._api_key:
            raise ProviderError("GROQ_API_KEY ausente. Configure no .env (GROQ_API_KEY=...).")
        if not self._allow_cloud:
            raise ProviderError("O envio de áudio ao Groq requer allow_cloud=True.")
        try:
            from groq import Groq
        except ImportError as e:
            raise ProviderError('Pacote groq nao instalado. Rode: pip install -e ".[cloud]"') from e
        return Groq(api_key=self._api_key)

    def transcribe_file(
        self,
        audio_path: Path | str,
        *,
        language: str | None = None,
    ) -> list[TranscriptEvent]:
        client = self._client()
        path = Path(audio_path)
        with path.open("rb") as f:
            resp = client.audio.transcriptions.create(
                file=(path.name, f.read()),
                model=self._model,
                language=language,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
        segments = getattr(resp, "segments", None) or []
        events: list[TranscriptEvent] = []
        for i, seg in enumerate(segments):
            fields = seg if isinstance(seg, dict) else seg.model_dump()
            start = float(fields.get("start") or 0.0)
            end = float(fields.get("end") or 0.0)
            text = str(fields.get("text") or "").strip()
            if not text:
                continue
            events.append(
                TranscriptEvent(
                    session_id=path.stem,
                    provider=self.name,
                    index=i,
                    start=start,
                    end=end,
                    text=text,
                    is_partial=False,
                    is_final=True,
                )
            )
        log.info("groq_batch_done", n=len(events), model=self._model)
        return events
