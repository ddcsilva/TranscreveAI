"""ProviderManager: seleciona e instancia providers a partir de um perfil."""

from __future__ import annotations

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.runtime import resolve_device
from app.providers.base import EventCallback, ProviderError, RealtimeProvider
from app.providers.local import LocalRealtimeProvider
from app.settings.profiles import Profile, ProfileConfig, get_profile
from app.transcription.schemas import TranscriptionParams

log = get_logger(__name__)


class ProviderManager:
    """Resolve qual provider usar para uma sessao realtime.

    Garante:
    - cloud bloqueado em Só neste computador mesmo com API key presente;
    - erro acionavel quando API key falta;
    - testes podem injetar providers fake.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def build_realtime(
        self,
        profile: Profile | str,
        session_id: str,
        on_event: EventCallback,
        *,
        params_override: TranscriptionParams | None = None,
    ) -> tuple[RealtimeProvider, ProfileConfig]:
        cfg = get_profile(profile)
        if not cfg.allow_cloud and cfg.provider != "local":
            raise ProviderError(f"O perfil {cfg.label} não envia áudio para a nuvem.")
        if cfg.allow_cloud and not self._settings.allow_cloud:
            raise ProviderError(
                f"O perfil {cfg.label} envia o áudio para a nuvem, que está bloqueada. "
                "Para liberar, defina TRANSCREVEAI_ALLOW_CLOUD=true no arquivo .env."
            )
        if cfg.provider == "local":
            base = params_override or TranscriptionParams(language=self._settings.language)
            device = base.device if params_override else self._settings.device
            # A tela já envia o dispositivo resolvido. Sondar de novo travaria a janela.
            if not params_override or device == "auto":
                device = resolve_device(device)
            params = base.model_copy(
                update={
                    "model": cfg.model,
                    "device": device,
                    "compute_type": "int8" if device == "cpu" else cfg.compute_type,
                    "vad_enabled": cfg.vad_enabled,
                    "batch_size": 1,
                }
            )
            return (
                LocalRealtimeProvider(
                    session_id=session_id,
                    on_event=on_event,
                    params=params,
                    chunk_seconds=cfg.chunk_seconds,
                ),
                cfg,
            )
        if cfg.provider == "deepgram":
            from app.providers.deepgram import DeepgramRealtimeProvider

            return (
                DeepgramRealtimeProvider(
                    session_id=session_id,
                    on_event=on_event,
                    api_key=self._settings.deepgram_api_key,
                    model=cfg.model,
                    language=(
                        params_override.language if params_override else self._settings.language
                    )
                    or "pt-BR",
                ),
                cfg,
            )
        raise ProviderError(f"Provider realtime nao suportado: {cfg.provider}")
