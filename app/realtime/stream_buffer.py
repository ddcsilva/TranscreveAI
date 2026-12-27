"""Buffer circular de audio para streaming em tempo real."""

from __future__ import annotations

import threading
from collections import deque

import numpy as np


class StreamBuffer:
    """Buffer FIFO de samples float32 thread-safe.

    Suporta concatenacao incremental e leitura de janelas com overlap.
    """

    def __init__(self, max_seconds: float, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self._max = int(max_seconds * sample_rate)
        self._buf: deque[np.ndarray] = deque()
        self._size = 0
        self._lock = threading.Lock()

    def write(self, samples: np.ndarray) -> None:
        if samples.dtype != np.float32:
            samples = samples.astype(np.float32)
        with self._lock:
            self._buf.append(samples)
            self._size += len(samples)
            while self._size > self._max and self._buf:
                front = self._buf.popleft()
                self._size -= len(front)

    def read_all(self) -> np.ndarray:
        with self._lock:
            if not self._buf:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(list(self._buf))

    def size_seconds(self) -> float:
        with self._lock:
            return self._size / self.sample_rate

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()
            self._size = 0
