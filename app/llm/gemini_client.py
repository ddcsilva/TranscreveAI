"""Cliente Google Gemini (via SDK google-genai). Implementa LLMProvider."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from app.core.logging import get_logger

log = get_logger(__name__)

_RETRY_BASE_SEC = 1.0
_DEFAULT_MODEL = "gemini-2.5-flash-preview-05-20"


class GeminiError(Exception):
    """Erro de comunicação com a API Google Gemini."""


class GeminiClient:
    """Cliente async para a API Google Gemini.

    Compatível com o Protocol ``LLMProvider`` de ``app.llm.base``.

    Usa o SDK ``google-genai`` (``from google import genai``). O SDK gerencia
    seu próprio ``httpx.AsyncClient`` internamente; reusamos a mesma instância
    de ``genai.Client`` em todas as chamadas e fechamos com ``close()``.

    Parâmetros
    ----------
    api_key:
        Chave de API obtida em https://aistudio.google.com/app/apikey.
    model:
        Modelo padrão (ex.: ``gemini-2.5-flash-preview-05-20``).
    timeout:
        Timeout em segundos para chamadas (aplicado via ``http_options``).
    max_retries:
        Tentativas em caso de rate-limit (429) ou erros transitórios.
    """

    def __init__(
        self,
        api_key: str,
        model: str = _DEFAULT_MODEL,
        *,
        timeout: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        if not api_key:
            raise GeminiError("GEMINI_API_KEY vazia.")
        self._api_key = api_key
        self.model = model
        self._timeout = timeout
        self._max_retries = max_retries
        self._client: Any | None = None
        self._client_lock: asyncio.Lock | None = None

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def _build_client(self) -> Any:
        try:
            from google import genai  # type: ignore[import-not-found]
            from google.genai import types as genai_types  # type: ignore[import-not-found]
        except ImportError as exc:
            raise GeminiError(
                "SDK google-genai não instalado. Instale com: pip install 'google-genai>=1.0,<2.0'"
            ) from exc

        # http_options.timeout aceita milissegundos no SDK
        http_options = genai_types.HttpOptions(timeout=int(self._timeout * 1000))
        return genai.Client(api_key=self._api_key, http_options=http_options)

    async def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if self._client_lock is None:
            self._client_lock = asyncio.Lock()
        async with self._client_lock:
            if self._client is None:
                self._client = self._build_client()
        return self._client

    async def close(self) -> None:
        """Fecha o cliente HTTP interno do SDK (se aberto)."""
        if self._client is None:
            return
        try:
            aio = getattr(self._client, "aio", None)
            if aio is not None and hasattr(aio, "aclose"):
                await aio.aclose()
        except Exception as exc:  # noqa: BLE001
            log.debug("gemini.close.error", error=str(exc))
        finally:
            self._client = None

    async def __aenter__(self) -> "GeminiClient":
        await self._get_client()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    # ── Interface pública ────────────────────────────────────────────────────

    async def chat(self, prompt: str, *, model: str | None = None) -> str:
        """Completa um prompt e retorna a resposta como string.

        Retry com backoff exponencial em rate-limit (429) e timeouts.
        """
        m = model or self.model
        client = await self._get_client()
        log.debug("gemini.chat.start", model=m, prompt_chars=len(prompt))

        last_exc: Exception | None = None
        for attempt in range(self._max_retries):
            try:
                resp = await client.aio.models.generate_content(
                    model=m,
                    contents=prompt,
                )
                text = getattr(resp, "text", None) or ""
                log.debug("gemini.chat.done", model=m, response_chars=len(text))
                return text
            except Exception as exc:  # noqa: BLE001
                if not _is_retryable(exc) or attempt == self._max_retries - 1:
                    raise GeminiError(f"Gemini API error: {exc}") from exc
                last_exc = exc
                wait = _RETRY_BASE_SEC * (2**attempt)
                log.warning(
                    "gemini.chat.retry",
                    attempt=attempt + 1,
                    max=self._max_retries,
                    wait_sec=wait,
                    error=str(exc),
                )
                await asyncio.sleep(wait)

        raise GeminiError(
            f"Gemini inacessível após {self._max_retries} tentativas: {last_exc}"
        ) from last_exc

    async def chat_stream(
        self, prompt: str, *, model: str | None = None
    ) -> AsyncIterator[str]:
        """Streaming de tokens via ``generate_content_stream``."""
        m = model or self.model
        client = await self._get_client()
        log.debug("gemini.stream.start", model=m)

        try:
            stream = await client.aio.models.generate_content_stream(
                model=m,
                contents=prompt,
            )
        except Exception as exc:  # noqa: BLE001
            raise GeminiError(f"Gemini stream error: {exc}") from exc

        async for chunk in stream:
            text = getattr(chunk, "text", None)
            if text:
                yield text

    async def is_available(self) -> bool:
        """Retorna True se o cliente pode ser construído e a API responde.

        Faz um request mínimo (``generate_content`` com prompt de 1 token).
        """
        if not self._api_key:
            return False
        try:
            client = await self._get_client()
            await asyncio.wait_for(
                client.aio.models.generate_content(model=self.model, contents="ok"),
                timeout=5.0,
            )
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("gemini.is_available.false", error=str(exc))
            return False


def _is_retryable(exc: BaseException) -> bool:
    """Heurística para identificar erros transitórios (rate-limit/timeout/5xx)."""
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    msg = str(exc).lower()
    if "429" in msg or "rate" in msg or "timeout" in msg or "deadline" in msg:
        return True
    code = getattr(exc, "code", None)
    if code in (429, 500, 502, 503, 504):
        return True
    status = getattr(exc, "status_code", None)
    if status in (429, 500, 502, 503, 504):
        return True
    return False
