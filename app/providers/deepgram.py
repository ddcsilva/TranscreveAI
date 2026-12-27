"""DeepgramRealtimeProvider: streaming WebSocket via deepgram-sdk v7+.

Lazy import — se o SDK nao estiver instalado, levanta `ProviderError` ao `start()`.
Roda um asyncio loop em thread dedicada para nao bloquear a UI.
"""

from __future__ import annotations

import asyncio
import queue
import threading
from typing import Any

import numpy as np

from app.core.logging import get_logger
from app.providers.base import (
    EventCallback,
    ProviderCapabilities,
    ProviderError,
    RealtimeProvider,
    TranscriptEvent,
)

log = get_logger(__name__)

SAMPLE_RATE = 16000


class DeepgramRealtimeProvider(RealtimeProvider):
    name = "deepgram"
    capabilities = ProviderCapabilities(
        supports_realtime=True,
        supports_batch=False,
        supports_diarization=True,
        supports_word_timestamps=True,
        requires_network=True,
        requires_api_key=True,
    )

    def __init__(
        self,
        session_id: str,
        on_event: EventCallback,
        *,
        api_key: str | None,
        model: str = "nova-2",
        language: str | None = "pt-BR",
        client_factory: Any | None = None,
    ) -> None:
        super().__init__(session_id, on_event)
        self._api_key = api_key
        self._model = model
        self._language = language
        self._client_factory = client_factory  # para testes
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._audio_q: queue.Queue[bytes | None] = queue.Queue()
        self._next_index = 0
        self._partial_index: int | None = None
        self._stop_event = threading.Event()

    # ---- API publica ----
    def start(self) -> None:
        if self._client_factory is None and not self._api_key:
            raise ProviderError(
                "DEEPGRAM_API_KEY ausente. Configure no .env (DEEPGRAM_API_KEY=...) "
                "ou nas variaveis de ambiente para usar o perfil Ultra Realtime."
            )
        if self._client_factory is None:
            try:
                from deepgram import AsyncDeepgramClient  # noqa: F401
            except ImportError as e:
                raise ProviderError(
                    'Pacote deepgram-sdk nao instalado. Rode: pip install -e ".[cloud]"'
                ) from e
        self._stop_event.clear()
        self._loop_thread = threading.Thread(
            target=self._run_loop, name="DeepgramLoop", daemon=True
        )
        self._loop_thread.start()
        log.info("deepgram_provider_started", model=self._model, lang=self._language)

    def feed_audio(self, samples: np.ndarray) -> None:
        if samples.size == 0:
            return
        # linear16 PCM mono 16kHz
        clipped = np.clip(samples, -1.0, 1.0)
        pcm16 = (clipped * 32767.0).astype(np.int16).tobytes()
        self._audio_q.put(pcm16)

    def stop(self) -> None:
        self._stop_event.set()
        self._audio_q.put(None)
        if self._loop_thread is not None:
            self._loop_thread.join(timeout=5)
            self._loop_thread = None
        log.info("deepgram_provider_stopped")

    # ---- internals ----
    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._stream())
        except Exception as e:  # noqa: BLE001
            log.error("deepgram_stream_failed", error=type(e).__name__)
        finally:
            loop.close()
            self._loop = None

    async def _stream(self) -> None:
        if self._client_factory is not None:
            connection_ctx = self._client_factory()
        else:
            from deepgram import AsyncDeepgramClient

            client = AsyncDeepgramClient(api_key=self._api_key)
            connection_ctx = client.listen.v1.connect(
                model=self._model,
                language=self._language,
                encoding="linear16",
                sample_rate=SAMPLE_RATE,
                interim_results=True,
                punctuate=True,
                smart_format=True,
            )

        async with connection_ctx as connection:
            recv_task = asyncio.create_task(self._receive(connection))
            send_task = asyncio.create_task(self._send(connection))
            await asyncio.gather(recv_task, send_task, return_exceptions=True)

    async def _send(self, connection: Any) -> None:
        loop = asyncio.get_running_loop()
        while True:
            chunk = await loop.run_in_executor(None, self._audio_q.get)
            if chunk is None:
                break
            try:
                await connection.send_media(chunk)
            except AttributeError:
                # alguns transports expoe send() generico
                await connection.send(chunk)
            except Exception as e:  # noqa: BLE001
                log.warning("deepgram_send_error", error=type(e).__name__)
                break
        # SDK v7: send_close_stream() sinaliza fim do stream; fallback para testes.
        try:
            await connection.send_close_stream()
        except AttributeError:
            try:
                await connection.finish()
            except Exception:  # noqa: BLE001
                log.warning("deepgram_finish_failed")
        except Exception:  # noqa: BLE001
            log.warning("deepgram_close_failed")

    async def _receive(self, connection: Any) -> None:
        async for message in connection:
            self._handle_message(message)

    @staticmethod
    def _attr(obj: Any, key: str, default: Any = None) -> Any:
        """Lê atributo de objeto Pydantic ou chave de dict."""
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    def _handle_message(self, message: Any) -> None:
        # Filtra mensagens que nao sao resultados de transcricao (Metadata, UtteranceEnd, etc.)
        # Verificamos pela presenca de 'channel' antes de prosseguir.
        try:
            channel = self._attr(message, "channel")
            if channel is None:
                return
            alts = self._attr(channel, "alternatives")
            if not alts:
                return
            alt = alts[0]
            text = self._attr(alt, "transcript")
            conf = self._attr(alt, "confidence")
            is_final = bool(self._attr(message, "is_final", False))
            start = float(self._attr(message, "start", 0.0) or 0.0)
            duration = float(self._attr(message, "duration", 0.0) or 0.0)
        except Exception:  # noqa: BLE001
            return
        if not text:
            return
        if self._partial_index is not None:
            idx = self._partial_index
            if is_final:
                self._partial_index = None
        else:
            idx = self._next_index
            self._next_index += 1
            if not is_final:
                self._partial_index = idx
        self.on_event(
            TranscriptEvent(
                session_id=self.session_id,
                provider=self.name,
                index=idx,
                start=start,
                end=start + duration,
                text=str(text),
                is_partial=not is_final,
                is_final=is_final,
                confidence=float(conf) if conf is not None else None,
            )
        )
