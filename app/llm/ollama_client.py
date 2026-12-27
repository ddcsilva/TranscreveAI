"""Cliente HTTP assíncrono para Ollama (instância local)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.logging import get_logger

log = get_logger(__name__)

_RETRY_BASE_SEC = 1.0  # backoff exponencial: 1s, 2s, 4s…


class OllamaError(Exception):
    """Erro de comunicação com o servidor Ollama."""


class OllamaClient:
    """Cliente async para a API Ollama local.

    Compatível com o Protocol ``LLMProvider`` de ``app.llm.base``.

    Mantém um ``httpx.AsyncClient`` persistente (criado lazily na primeira
    chamada ou em ``__aenter__``) para reaproveitar conexões TCP/keep-alive
    entre as dezenas de chamadas que o pipeline semântico faz.

    Parâmetros
    ----------
    base_url:
        URL base do servidor Ollama. Padrão: ``http://localhost:11434``.
    model:
        Modelo padrão usado quando ``model`` não é especificado em ``chat()``.
    timeout:
        Timeout em segundos para chamadas de geração (padrão: 120s para modelos grandes).
    max_retries:
        Número de tentativas em caso de timeout ou erro de conexão.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen3:14b",
        *,
        timeout: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._timeout = timeout
        self._max_retries = max_retries
        self._client: httpx.AsyncClient | None = None
        self._client_lock: asyncio.Lock | None = None

    # ── Lifecycle ────────────────────────────────────────────────────────────

    async def _get_client(self) -> httpx.AsyncClient:
        """Lazy-init do AsyncClient persistente (com reaproveitamento TCP/keep-alive)."""
        if self._client is not None:
            return self._client
        if self._client_lock is None:
            self._client_lock = asyncio.Lock()
        async with self._client_lock:
            if self._client is None:
                self._client = httpx.AsyncClient(
                    trust_env=False,
                    timeout=self._timeout,
                    limits=httpx.Limits(
                        max_connections=10,
                        max_keepalive_connections=5,
                    ),
                )
        return self._client

    async def close(self) -> None:
        """Fecha o AsyncClient persistente (se criado)."""
        if self._client is not None:
            try:
                await self._client.aclose()
            finally:
                self._client = None

    async def __aenter__(self) -> OllamaClient:
        await self._get_client()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    # ── Interface pública ────────────────────────────────────────────────────

    async def chat(self, prompt: str, *, model: str | None = None) -> str:
        """Completa um prompt e retorna a resposta como string.

        Faz até ``max_retries`` tentativas com backoff exponencial em caso de
        ``TimeoutException`` ou ``ConnectError``.
        """
        m = model or self.model
        payload = {"model": m, "prompt": prompt, "stream": False}
        if m.startswith("qwen3:"):
            payload["think"] = False
        log.debug("ollama.chat.start", model=m, prompt_chars=len(prompt))

        client = await self._get_client()
        last_exc: Exception | None = None
        for attempt in range(self._max_retries):
            try:
                resp = await client.post(
                    f"{self._base_url}/api/generate",
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                result: str = data.get("response", "")
                log.debug("ollama.chat.done", model=m, response_chars=len(result))
                return result
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_exc = exc
                wait = _RETRY_BASE_SEC * (2**attempt)
                log.warning(
                    "ollama.chat.retry",
                    attempt=attempt + 1,
                    max=self._max_retries,
                    wait_sec=wait,
                    error=str(exc),
                )
                await asyncio.sleep(wait)
            except httpx.HTTPStatusError as exc:
                raise OllamaError(f"Ollama HTTP {exc.response.status_code}") from exc

        raise OllamaError(
            f"Ollama inacessível após {self._max_retries} tentativas: {last_exc}"
        ) from last_exc

    async def chat_stream(self, prompt: str, *, model: str | None = None) -> AsyncIterator[str]:
        """Completa um prompt com streaming. Faz yield de cada token recebido.

        Não possui retry — streaming parcial não é seguro de repetir.
        """
        m = model or self.model
        payload = {"model": m, "prompt": prompt, "stream": True}
        if m.startswith("qwen3:"):
            payload["think"] = False
        log.debug("ollama.stream.start", model=m)

        client = await self._get_client()
        async with client.stream("POST", f"{self._base_url}/api/generate", json=payload) as resp:
            resp.raise_for_status()
            async for raw_line in resp.aiter_lines():
                if not raw_line:
                    continue
                try:
                    chunk = json.loads(raw_line)
                    if token := chunk.get("response"):
                        yield token
                    if chunk.get("done"):
                        break
                except json.JSONDecodeError:
                    log.debug("ollama.stream.bad_line", chars=len(raw_line))
                    continue

    async def is_available(self) -> bool:
        """Retorna True se o Ollama está acessível e tem pelo menos um modelo carregado."""
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                return bool(data.get("models"))
        except Exception:  # noqa: BLE001
            return False

    async def model_available(self, model: str) -> bool:
        """Verifica se um modelo específico está disponível localmente no Ollama."""
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                names = [m["name"] for m in data.get("models", [])]
                # match por prefixo: "qwen3:14b" encontra "qwen3:14b-instruct-q4_K_M"
                return any(model in name for name in names)
        except Exception:  # noqa: BLE001
            return False
