"""Testes unitários para OllamaClient (sem I/O real — httpx mockado)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.llm.ollama_client import OllamaClient, OllamaError

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture()
def client() -> OllamaClient:
    return OllamaClient(
        base_url="http://localhost:11434",
        model="test-model",
        timeout=5.0,
        max_retries=3,
    )


def _mock_async_client(
    *,
    get_resp: dict | None = None,
    post_resp: dict | None = None,
    get_side_effect: Exception | None = None,
    post_side_effect: Exception | list | None = None,
) -> AsyncMock:
    """Constrói um mock de httpx.AsyncClient como context manager."""
    mock = AsyncMock()
    mock.__aenter__.return_value = mock
    mock.__aexit__.return_value = None

    if get_side_effect is not None:
        mock.get.side_effect = get_side_effect
    elif get_resp is not None:
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = get_resp
        mock.get.return_value = resp

    if post_side_effect is not None:
        mock.post.side_effect = post_side_effect
    elif post_resp is not None:
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = post_resp
        mock.post.return_value = resp

    return mock


# ── is_available ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_is_available_true(client: OllamaClient) -> None:
    mock = _mock_async_client(get_resp={"models": [{"name": "qwen3:14b"}]})
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        assert await client.is_available() is True


@pytest.mark.asyncio
async def test_is_available_false_no_models(client: OllamaClient) -> None:
    mock = _mock_async_client(get_resp={"models": []})
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        assert await client.is_available() is False


@pytest.mark.asyncio
async def test_is_available_false_connection_error(client: OllamaClient) -> None:
    mock = _mock_async_client(get_side_effect=httpx.ConnectError("Connection refused"))
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        assert await client.is_available() is False


@pytest.mark.asyncio
async def test_is_available_false_http_error(client: OllamaClient) -> None:
    request = httpx.Request("GET", "http://localhost:11434/api/tags")
    response = httpx.Response(503, request=request)
    mock = _mock_async_client(
        get_side_effect=httpx.HTTPStatusError("503", request=request, response=response)
    )
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        assert await client.is_available() is False


# ── chat ──────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_chat_returns_response(client: OllamaClient) -> None:
    mock = _mock_async_client(post_resp={"response": "Olá, mundo!", "done": True})
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        result = await client.chat("Diga olá")
    assert result == "Olá, mundo!"


@pytest.mark.asyncio
async def test_chat_uses_override_model(client: OllamaClient) -> None:
    mock = _mock_async_client(post_resp={"response": "resposta", "done": True})
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        await client.chat("Olá", model="outro-modelo")

    call_kwargs = mock.post.call_args
    assert call_kwargs.kwargs["json"]["model"] == "outro-modelo"


@pytest.mark.asyncio
async def test_chat_uses_default_model_when_not_overridden(client: OllamaClient) -> None:
    mock = _mock_async_client(post_resp={"response": "ok", "done": True})
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        await client.chat("Teste")

    call_kwargs = mock.post.call_args
    assert call_kwargs.kwargs["json"]["model"] == "test-model"


@pytest.mark.asyncio
async def test_chat_retries_on_timeout(client: OllamaClient) -> None:
    """Dois timeouts seguidos de sucesso → retorna resposta na 3ª tentativa."""
    success_resp = MagicMock()
    success_resp.raise_for_status = MagicMock()
    success_resp.json.return_value = {"response": "ok", "done": True}

    mock = _mock_async_client(
        post_side_effect=[
            httpx.TimeoutException("timeout"),
            httpx.TimeoutException("timeout"),
            success_resp,
        ]
    )
    with (
        patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock),
        patch("app.llm.ollama_client.asyncio.sleep", new_callable=AsyncMock),
    ):
        result = await client.chat("teste")

    assert result == "ok"
    assert mock.post.call_count == 3


@pytest.mark.asyncio
async def test_chat_raises_after_max_retries() -> None:
    """Após esgotar max_retries em ConnectError deve levantar OllamaError."""
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="m",
        timeout=1.0,
        max_retries=2,
    )
    mock = _mock_async_client(post_side_effect=httpx.ConnectError("refused"))

    with (
        patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock),
        patch("app.llm.ollama_client.asyncio.sleep", new_callable=AsyncMock),
        pytest.raises(OllamaError),
    ):
        await client.chat("teste")

    assert mock.post.call_count == 2  # max_retries=2


@pytest.mark.asyncio
async def test_chat_raises_on_http_status_error(client: OllamaClient) -> None:
    """HTTPStatusError não é retentado — deve ser relançado como OllamaError."""
    request = httpx.Request("POST", "http://localhost:11434/api/generate")
    response = httpx.Response(422, request=request)

    mock = _mock_async_client(
        post_side_effect=httpx.HTTPStatusError("422", request=request, response=response)
    )
    with (
        patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock),
        pytest.raises(OllamaError, match="422"),
    ):
        await client.chat("teste")

    # Não houve retry para erro HTTP
    assert mock.post.call_count == 1


@pytest.mark.asyncio
async def test_qwen3_direct_response_only(client: OllamaClient) -> None:
    mock = _mock_async_client(post_resp={"response": "resposta"})
    with patch("app.llm.ollama_client.httpx.AsyncClient", return_value=mock):
        await client.chat("teste", model="qwen3:1.7b")
        assert mock.post.call_args.kwargs["json"]["think"] is False
        await client.chat("teste", model="outro")
        assert "think" not in mock.post.call_args.kwargs["json"]
