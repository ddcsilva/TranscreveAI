"""Fábrica de LLMProvider — escolhe Ollama (local) ou Gemini (cloud) por settings."""

from __future__ import annotations

from urllib.parse import urlsplit

from app.core.config import Settings
from app.llm.base import LLMProvider
from app.llm.gemini_client import GeminiClient
from app.llm.ollama_client import OllamaClient


def create_llm_provider(settings: Settings) -> LLMProvider:
    """Cria o LLMProvider correto baseado em ``settings.llm_provider``.

    Raises
    ------
    ValueError
        Se o provider for ``gemini`` e ``GEMINI_API_KEY`` não estiver configurada.
    """
    provider = settings.llm_provider
    if provider == "ollama":
        url = urlsplit(settings.ollama_base_url)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username:
            raise ValueError("URL do Ollama inválida.")
        if url.hostname not in {"localhost", "127.0.0.1", "::1"} and (
            not settings.allow_cloud or url.scheme != "https"
        ):
            raise ValueError("Ollama remoto requer HTTPS e TRANSCREVEAI_ALLOW_CLOUD=true.")
        return OllamaClient(
            base_url=str(settings.ollama_base_url),
            model=settings.ollama_model,
            timeout=settings.ollama_timeout_sec,
            max_retries=3,
        )
    if provider == "gemini":
        if not settings.allow_cloud:
            raise ValueError(
                "O Gemini envia texto ao Google. Defina TRANSCREVEAI_ALLOW_CLOUD=true para habilitar."
            )
        if not settings.gemini_api_key:
            raise ValueError(
                "GEMINI_API_KEY não configurada em .env (necessária para llm_provider=gemini)."
            )
        return GeminiClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout=settings.gemini_timeout_sec,
            max_retries=3,
        )
    raise ValueError(f"llm_provider desconhecido: {provider!r}")
