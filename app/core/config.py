"""Configuracoes centralizadas (Pydantic Settings + .env)."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    return Path.home() / ".transcreveai"


class Settings(BaseSettings):
    """Configuracao da aplicacao.

    Le variaveis de ambiente prefixadas com ``TRANSCREVEAI_`` e tambem do ``.env``.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="TRANSCREVEAI_",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Hardware / runtime ---
    device: Literal["auto", "cuda", "cpu"] = "auto"
    compute_type: Literal["auto", "float16", "int8_float16", "int8", "float32"] = "auto"

    # --- Modelo ---
    # "turbo" = large-v3-turbo: 8x mais rápido que large-v3, ~1% de degradação em WER.
    # large-v3 era o default anterior mas exige 10GB VRAM e é 8x mais lento — inadequado como padrão.
    model: str = "turbo"
    models_dir: Path | None = None
    language: str | None = None  # None = autodetect
    vad_enabled: bool = True
    batch_size: int = Field(default=8, ge=1, le=64)

    # --- Concorrencia ---
    max_concurrent_jobs: int = Field(default=1, ge=1, le=8)

    # --- Persistencia ---
    data_dir: Path = Field(default_factory=_default_data_dir)

    # --- Logging ---
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- Credenciais ---
    huggingface_token: str | None = Field(default=None, alias="HUGGINGFACE_TOKEN")
    deepgram_api_key: str | None = Field(default=None, alias="DEEPGRAM_API_KEY")
    groq_api_key: str | None = Field(default=None, alias="GROQ_API_KEY")

    # --- Realtime / perfis ---
    default_profile: Literal[
        "economy", "balanced", "ultra_realtime", "premium_accuracy", "offline_safe"
    ] = "balanced"
    allow_cloud: bool = False  # opt-in global; perfil cloud sempre exige True

    # --- AI / Ollama ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:14b"
    ollama_fallback_model: str = "qwen3:8b"
    ollama_timeout_sec: float = Field(default=120.0, ge=10.0)
    ollama_max_concurrent: int = Field(default=2, ge=1, le=8)
    auto_insights: bool = False  # gerar insights automaticamente ao finalizar sessão

    # --- LLM Provider (camada semântica) ---
    llm_provider: Literal["ollama", "gemini"] = "ollama"

    # --- Gemini (cloud opcional) ---
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = "gemini-3-flash-preview"
    gemini_timeout_sec: float = Field(default=60.0, ge=5.0)

    @field_validator("language", mode="before")
    @classmethod
    def _empty_language_to_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("models_dir", mode="before")
    @classmethod
    def _empty_models_dir_to_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    # --- Derivados ---
    @property
    def database_path(self) -> Path:
        return self.data_dir / "transcreveai.sqlite3"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.exports_dir, self.tmp_dir, self.logs_dir):
            p.mkdir(parents=True, exist_ok=True)


_settings: Settings | None = None


def get_settings(reload: bool = False) -> Settings:
    """Singleton de Settings (carrega .env uma vez)."""
    global _settings
    if _settings is None or reload:
        _settings = Settings()
        _settings.ensure_dirs()
    return _settings
