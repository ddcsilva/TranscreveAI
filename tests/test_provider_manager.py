import pytest

from app.core.config import Settings
from app.providers.base import ProviderError
from app.providers.local import LocalRealtimeProvider
from app.providers.manager import ProviderManager
from app.settings.profiles import Profile


def _settings(**kw):
    return Settings(_env_file=None, **kw)


def test_manager_builds_local_for_balanced():
    mgr = ProviderManager(_settings())
    prov, cfg = mgr.build_realtime(Profile.BALANCED, "sid", lambda e: None)
    assert isinstance(prov, LocalRealtimeProvider)
    assert cfg.profile is Profile.BALANCED


def test_manager_offline_safe_returns_local_even_with_key():
    mgr = ProviderManager(_settings(deepgram_api_key="fake"))
    prov, cfg = mgr.build_realtime(Profile.OFFLINE_SAFE, "sid", lambda e: None)
    assert isinstance(prov, LocalRealtimeProvider)
    assert cfg.allow_cloud is False


def test_manager_ultra_realtime_blocked_when_cloud_disabled():
    """Manager rejeita perfil cloud quando allow_cloud=False nas settings globais."""
    mgr = ProviderManager(_settings(deepgram_api_key="fake", allow_cloud=False))
    with pytest.raises(ProviderError, match="TRANSCREVEAI_ALLOW_CLOUD"):
        mgr.build_realtime(Profile.ULTRA_REALTIME, "sid", lambda e: None)


def test_manager_ultra_realtime_without_key_fails_at_start():
    """Quando allow_cloud=True mas sem API key, erro deve ocorrer no start()."""
    mgr = ProviderManager(_settings(deepgram_api_key=None, allow_cloud=True))
    prov, _cfg = mgr.build_realtime(Profile.ULTRA_REALTIME, "sid", lambda e: None)
    # Construir e permitido; start exige a chave.
    with pytest.raises(ProviderError):
        prov.start()


def test_profile_overrides_batch_model_and_respects_cpu():
    from app.transcription.schemas import TranscriptionParams

    manager = ProviderManager(_settings())
    provider, cfg = manager.build_realtime(
        "economy",
        "demo",
        lambda _: None,
        params_override=TranscriptionParams(model="large-v3", device="cpu", language="pt"),
    )
    assert provider.params.model == cfg.model == "small"
    assert provider.params.language == "pt"
    assert provider.params.device == "cpu"
    assert provider.params.compute_type == "int8"
