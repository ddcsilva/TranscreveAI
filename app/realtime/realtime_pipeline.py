"""Pipeline realtime baseado em providers (Local/Deepgram/Groq).

Compatibilidade: a API `RealtimePipeline(params, on_segment, source, device, window_seconds)`
foi preservada. Quando `profile` e fornecido, o provider e resolvido via `ProviderManager`;
caso contrario, usa LocalRealtimeProvider com `params`.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from app.core.config import get_settings
from app.core.events import SegmentEvent
from app.core.logging import get_logger
from app.database.library import Recorder, session_lock
from app.providers.base import RealtimeProvider
from app.providers.local import LocalRealtimeProvider
from app.providers.manager import ProviderManager
from app.realtime.stabilizer import TranscriptStabilizer
from app.realtime.sync import AudioRouter
from app.settings.profiles import Profile
from app.transcription.schemas import TranscriptionParams

from .capture import INPUT_FRAMES, SAMPLE_RATE, LoopbackCapture, MicrophoneCapture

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
        record: bool = False,
    ) -> None:
        self.params = params
        self.on_segment = on_segment
        self.source = source
        self.device = device
        self.window_seconds = window_seconds  # mantido para compat; nao usado pelo provider
        self.session_id = session_id or f"rt-{uuid.uuid4().hex}"
        self._repository = repository
        self._stop = threading.Event()
        self._captures = []
        self.router = None
        self.partial = False
        self.record = record
        self._recorder = None
        self._persisted = False
        self._lock = None
        self._capacity = int(max_buffer_seconds * SAMPLE_RATE / INPUT_FRAMES)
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
            )
            self._profile_cfg = None

    @property
    def provider(self) -> RealtimeProvider:
        return self._provider

    def _emit_segment(self, ev: SegmentEvent) -> None:
        if self._stop.is_set():
            return
        try:
            self.on_segment(ev)
        finally:
            if self._repository is not None:
                try:
                    self._repository.append_event(self.session_id, ev)
                except Exception as e:  # noqa: BLE001
                    self.partial = True
                    log.warning("rt_persist_failed", error=str(e))

    @property
    def incomplete(self):
        return bool(
            self.partial
            or getattr(self._provider, "partial", False)
            or (self.router and self.router.partial)
            or any(c.error for c in self._captures)
        )

    @property
    def problem(self) -> str:
        """Motivo de uma sessão incompleta, em linguagem para a tela."""
        if self.router and self.router.disk_error:
            return "A gravação parou. Verifique o disco. O reconhecimento continua."
        if reason := getattr(self._provider, "error", ""):
            return reason
        if any(c.error for c in self._captures):
            return "O dispositivo de áudio falhou ou perdeu trechos."
        return ""

    def start(self) -> None:
        if self.source not in ("mic", "loopback", "mix"):
            raise ValueError("Fonte de áudio desconhecida.")
        if (self.record or self.source == "mix") and self._provider.name != "local":
            raise ValueError("Use um perfil local para combinar fontes ou gravar.")
        if self.record and self._repository is None:
            raise ValueError("Gravação requer uma biblioteca.")
        self._stop.clear()
        sources = ("mic", "loopback") if self.source == "mix" else (self.source,)
        self._provider.start()
        try:
            if self._repository is not None:
                self._lock = session_lock(self._repository.connection, self.session_id)
                if self._lock is None:
                    raise RuntimeError("Biblioteca em uso ou sem permissão de escrita.")
                cfg = self._profile_cfg
                self._repository.start_session(
                    self.session_id,
                    profile=cfg.profile.value if cfg else "local",
                    provider=self._provider.name,
                    model=cfg.model if cfg else self.params.model,
                    language=self.params.language,
                    source=self.source,
                )
                self._persisted = True
                if self.record:
                    self._recorder = Recorder(self._repository.connection, self.session_id, sources)
            self.router = AudioRouter(
                sources, self._provider.feed_audio, self._recorder, self._capacity * len(sources)
            )
            self.router.start()
            for name in sources:

                def feed(data, source=name):
                    self.router.submit(source, data)

                capture = (
                    MicrophoneCapture(feed, device=self.device)
                    if name == "mic"
                    else LoopbackCapture(feed)
                )
                self._captures.append(capture)
                capture.start()
        except Exception:
            self.stop(status="failed")
            raise
        log.info(
            "realtime_started",
            source=self.source,
            provider=self._provider.name,
            session=self.session_id,
        )

    def stop(self, status="finished"):
        if self._stop.is_set():
            return
        for capture in reversed(self._captures):
            try:
                capture.stop()
            except Exception:
                self.partial = True
                log.warning("capture_stop_error")
        captured_until = datetime.now(UTC).isoformat()
        if self.router:
            self.router.stop()
        try:
            self._provider.stop()
        except Exception:
            self.partial = True
            log.warning("provider_stop_error")
        self._stop.set()
        self.partial = self.incomplete
        if self._recorder:
            try:
                if not self._recorder.close(self.partial or status == "failed"):
                    self.partial = True
            except Exception:
                self.partial = True
                log.warning("recorder_close_failed")
        if self.partial and status == "finished":
            status = "partial"
        try:
            if self._persisted:
                self._repository.finish_session(
                    self.session_id, status=status, finished_at=captured_until
                )
        finally:
            if self._lock:
                self._lock.unlock()
        log.info("realtime_stopped", session=self.session_id, status=status)
        return status
