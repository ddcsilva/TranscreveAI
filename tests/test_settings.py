from pathlib import Path

import pytest

from app.core.config import Settings
from app.llm.factory import create_llm_provider
from app.llm.gemini_client import GeminiClient
from app.llm.ollama_client import OllamaClient


def test_example_uses_local_defaults(monkeypatch):
    for name in ("TRANSCREVEAI_DATA_DIR", "GEMINI_API_KEY", "TRANSCREVEAI_ALLOW_CLOUD"):
        monkeypatch.delenv(name, raising=False)
    cfg = Settings(_env_file=Path(".env.example"))
    assert cfg.data_dir == Path.home() / ".transcreveai"
    assert cfg.gemini_api_key is None and cfg.models_dir is None
    assert cfg.model == "turbo" and not cfg.allow_cloud
    assert isinstance(create_llm_provider(cfg), OllamaClient)


def test_gemini_requires_opt_in_and_key():
    cfg = Settings(
        _env_file=None, llm_provider="gemini", allow_cloud=False, gemini_api_key="example-value"
    )
    assert "example-value" not in repr(cfg) + cfg.model_dump_json()
    with pytest.raises(ValueError, match="ALLOW_CLOUD"):
        create_llm_provider(cfg)
    cfg.allow_cloud = True
    assert isinstance(create_llm_provider(cfg), GeminiClient)
    cfg.gemini_api_key = None
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        create_llm_provider(cfg)


@pytest.mark.parametrize(
    "url,enabled",
    [("https://remote.invalid", False), ("http://remote.invalid", True), ("file:///x", True)],
)
def test_rejects_unsafe_ollama_urls(url, enabled):
    with pytest.raises(ValueError):
        create_llm_provider(Settings(_env_file=None, ollama_base_url=url, allow_cloud=enabled))


def test_application_version_matches_package():
    import tomllib
    from pathlib import Path

    from app import __version__

    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    assert tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"] == __version__
