"""Protocol LLMProvider — interface comum para providers de linguagem local."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    """Interface assíncrona para providers de linguagem.

    Implementações: OllamaClient (Fase 1). Futuros: llama.cpp, LM Studio, etc.
    """

    async def chat(self, prompt: str, *, model: str | None = None) -> str:
        """Envia um prompt e retorna a resposta completa."""
        ...

    async def chat_stream(self, prompt: str, *, model: str | None = None) -> AsyncIterator[str]:
        """Envia um prompt e faz yield de tokens conforme chegam."""
        ...

    async def is_available(self) -> bool:
        """Retorna True se o provider está acessível e pronto para uso."""
        ...
