import asyncio

import numpy as np

from app.providers.deepgram import DeepgramRealtimeProvider


class _FakeConnection:
    def __init__(self, messages):
        self._messages = list(messages)
        self.sent = []
        self.finished = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def send_media(self, data):
        self.sent.append(data)

    async def send_close_stream(self):
        self.finished = True

    async def finish(self):
        self.finished = True

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        for m in self._messages:
            await asyncio.sleep(0)
            yield m


def test_deepgram_emits_partial_then_final():
    msgs = [
        {
            "is_final": False,
            "start": 0.0,
            "duration": 1.0,
            "channel": {"alternatives": [{"transcript": "ola", "confidence": 0.7}]},
        },
        {
            "is_final": True,
            "start": 0.0,
            "duration": 1.2,
            "channel": {"alternatives": [{"transcript": "ola mundo", "confidence": 0.93}]},
        },
    ]
    events = []
    fake = _FakeConnection(msgs)
    prov = DeepgramRealtimeProvider(
        session_id="s",
        on_event=events.append,
        api_key=None,
        client_factory=lambda: fake,
    )
    prov.start()
    prov.feed_audio(np.ones(1600, dtype=np.float32) * 0.1)
    prov.stop()

    assert len(events) == 2
    assert events[0].is_partial and not events[0].is_final
    assert events[1].is_final and events[1].text == "ola mundo"
    assert events[0].index == events[1].index  # mesma revisao
    assert events[1].confidence == 0.93
    assert fake.sent  # audio enviado
    assert fake.finished


def test_deepgram_requires_key_when_no_factory():
    import pytest

    from app.providers.base import ProviderError

    prov = DeepgramRealtimeProvider(
        session_id="s",
        on_event=lambda e: None,
        api_key=None,
    )
    with pytest.raises(ProviderError):
        prov.start()


def test_deepgram_refused_connection_stops_the_start():
    import pytest

    from app.providers.base import ProviderError

    def refuse():
        raise OSError("401")

    prov = DeepgramRealtimeProvider("s", lambda _: None, api_key="x", client_factory=refuse)
    with pytest.raises(ProviderError, match="Deepgram"):
        prov.start()
    assert prov.partial


def test_deepgram_lost_connection_marks_session_partial():
    import time

    class Dropped(_FakeConnection):
        async def _iter(self):
            raise ConnectionError("caiu")
            yield

    prov = DeepgramRealtimeProvider(
        "s", lambda _: None, api_key="x", client_factory=lambda: Dropped([])
    )
    prov.start()
    deadline = time.monotonic() + 3
    while not prov.partial and time.monotonic() < deadline:
        time.sleep(0.01)
    prov.stop()
    assert prov.partial and "Deepgram" in prov.error
