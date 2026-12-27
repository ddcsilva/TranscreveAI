"""Pipeline realtime baseado em providers (Local/Deepgram/Groq).

Compatibilidade: a API `RealtimePipeline(params, on_segment, source, device, window_seconds)`
foi preservada. Quando `profile` e fornecido, o provider e resolvido via `ProviderManager`;
caso contrario, usa LocalRealtimeProvider com `params`.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable

from app.core.config import get_settings
from app.core.events import SegmentEvent
from app.core.logging import get_logger
from app.providers.base import RealtimeProvider
from app.providers.local import LocalRealtimeProvider
from app.providers.manager import ProviderManager
from app.realtime.stabilizer import TranscriptStabilizer
from app.settings.profiles import Profile
from app.transcription.schemas import TranscriptionParams

from .capture import LoopbackCapture, MicrophoneCapture

log = get_logger(__name__)

SegmentCb = Callable[[SegmentEvent], None]


class RealtimePipeline:
    """Captura -> Provider -> Stabilizer -> SegmentEvent na UI."""

    def __init__(
        self,
        params: TranscriptionParams,
        on_segment: SegmentCb,
        *,
        source: str = "mic",
        device: int | None = None,
        window_seconds: float = 1.5,
        max_buffer_seconds: float = 30.0,
        profile: Profile | str | None = None,
        provider: RealtimeProvider | None = None,
        session_id: str | None = None,
        repository: object | None = None,
    ) -> None:
        self.params = params
        self.on_segment = on_segment
        self.source = source
        self.device = device
        self.window_seconds = window_seconds  # mantido para compat; nao usado pelo provider
        self.session_id = session_id or f"rt-{uuid.uuid4().hex[:8]}"
        self._repository = repository
        self._stop = threading.Event()
        self._capture: MicrophoneCapture | LoopbackCapture | None = None
        self._stabilizer = TranscriptStabilizer(
            job_id=self.session_id, on_segment=self._emit_segment
        )

        if provider is not None:
            self._provider = provider
            self._profile_cfg = None
        elif profile is not None:
            manager = ProviderManager(get_settings())
            self._provider, self._profile_cfg = manager.build_realtime(
                profile=profile,
                session_id=self.session_id,
                on_event=self._stabilizer.handle,
                params_override=params,
            )
        else:
            self._provider = LocalRealtimeProvider(
                session_id=self.session_id,
                on_event=self._stabilizer.handle,
                params=params,
                chunk_seconds=window_seconds,
                overlap_seconds=0.3,
            )
            self._profile_cfg = None

    @property
    def provider(self) -> RealtimeProvider:
        return self._provider

    def _emit_segment(self, ev: SegmentEvent) -> None:
        try:
            self.on_segment(ev)
        finally:
            if self._repository is not None:
                try:
                    self._repository.append_event(self.session_id, ev)
                except Exception as e:  # noqa: BLE001
                    log.warning("rt_persist_failed", error=str(e))

    def start(self) -> None:
        self._stop.clear()
        self._provider.start()
        if self.source == "loopback":
            self._capture = LoopbackCapture(on_audio=self._provider.feed_audio)
        else:
            self._capture = MicrophoneCapture(
                on_audio=self._provider.feed_audio, device=self.device
            )
        if self._repository is not None and self._profile_cfg is not None:
            try:
                self._repository.start_session(
                    self.session_id,
                    profile=self._profile_cfg.profile.value,
                    provider=self._provider.name,
                    model=self._profile_cfg.model,
                    language=self.params.language,
                    source=self.source,
                )
            except Exception as e:  # noqa: BLE001
                log.warning("rt_session_persist_failed", error=str(e))
        try:
            self._capture.start()
        except Exception:
            self.stop(status="failed")
            raise
        log.info(
            "realtime_started",
            source=self.source,
            provider=self._provider.name,
            session=self.session_id,
        )

    def stop(self, status: str = "finished") -> None:
        self._stop.set()
        if self._capture is not None:
            try:
                self._capture.stop()
            except Exception as exc:
                log.warning("capture_stop_error", error=str(exc))
            finally:
                self._capture = None
        try:
            self._provider.stop()
        except Exception as e:  # noqa: BLE001
            log.warning("provider_stop_error", error=str(e))
        if self._repository is not None:
            try:
                self._repository.finish_session(self.session_id, status=status)
            except Exception:  # noqa: BLE001
                log.warning("rt_session_finish_failed")
        log.info("realtime_stopped", session=self.session_id)
