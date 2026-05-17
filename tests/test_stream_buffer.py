from __future__ import annotations

import numpy as np

from app.realtime.stream_buffer import StreamBuffer


def test_buffer_write_and_read() -> None:
    buf = StreamBuffer(max_seconds=2.0, sample_rate=16000)
    chunk = np.ones(8000, dtype=np.float32)
    buf.write(chunk)
    buf.write(chunk)
    assert abs(buf.size_seconds() - 1.0) < 1e-6
    out = buf.read_all()
    assert out.shape == (16000,)


def test_buffer_drops_oldest() -> None:
    buf = StreamBuffer(max_seconds=1.0, sample_rate=16000)
    a = np.full(16000, 1.0, dtype=np.float32)
    b = np.full(16000, 2.0, dtype=np.float32)
    buf.write(a)
    buf.write(b)
    out = buf.read_all()
    # so o ultimo chunk (b) cabe
    assert out.shape == (16000,)
    assert np.all(out == 2.0)


def test_buffer_clear() -> None:
    buf = StreamBuffer(max_seconds=2.0)
    buf.write(np.zeros(1000, dtype=np.float32))
    buf.clear()
    assert buf.size_seconds() == 0.0
    assert buf.read_all().shape == (0,)
