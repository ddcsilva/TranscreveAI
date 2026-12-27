"""Linha do tempo comum para as fontes de uma reunião, antes das janelas do ASR."""

from __future__ import annotations

import queue
import threading
from time import monotonic

import numpy as np

from app.core.logging import get_logger
from app.realtime.capture import BLOCK_SIZE, SAMPLE_RATE

log = get_logger(__name__)


class Timeline:
    """Fecha blocos de 100 ms com até 300 ms de tolerância a atrasos.

    Cada callback informa o instante ao término do bloco. O contador de amostras
    absorve jitter. Corrigimos desvio sustentado por reamostragem e preenchemos
    lacunas maiores com silêncio, sem repetir dados na faixa saudável.
    """

    def __init__(self, sources, emit):
        self.sources = sources
        self.emit = emit
        self.origin = None
        self.cursor = 0
        self.ends = dict.fromkeys(sources, 0)
        self.skew = dict.fromkeys(sources, 0.0)
        self.pending = {}
        self.gaps = 0
        self.seen = set()

    def add(self, name, samples, end):
        if not len(samples):
            return
        if self.origin is None:
            self.origin = end - len(samples) / SAMPLE_RATE
        observed = round((end - self.origin) * SAMPLE_RATE) - len(samples)
        start = self.ends[name]
        if name not in self.seen:
            start = max(0, observed)
            self.seen.add(name)
        error = observed - start
        self.skew[name] = 0.9 * self.skew[name] + 0.1 * error
        if error > BLOCK_SIZE * 0.85:
            # Não gerar horas de silêncio depois de suspender o computador.
            start = observed
            if start - self.cursor > 30 * SAMPLE_RATE:
                self.origin += (start - self.cursor) / SAMPLE_RATE
                start = self.cursor
            self.gaps += 1
            self.skew[name] = 0
        elif abs(self.skew[name]) > SAMPLE_RATE * 0.008:
            adjust = int(np.clip(self.skew[name] * 0.08, -len(samples) * 0.01, len(samples) * 0.01))
            if adjust:
                samples = np.interp(
                    np.linspace(0, len(samples) - 1, len(samples) + adjust),
                    np.arange(len(samples)),
                    samples,
                ).astype(np.float32)
        self.ends[name] = start + len(samples)
        pos = max(start, self.cursor)
        while pos < self.ends[name]:
            block, offset = divmod(pos, BLOCK_SIZE)
            group = self.pending.setdefault(block, {})
            if name not in group:
                group[name] = np.zeros(BLOCK_SIZE, dtype=np.float32)
            n = min(BLOCK_SIZE - offset, self.ends[name] - pos)
            group[name][offset : offset + n] = samples[pos - start : pos - start + n]
            pos += n
        self._drain(max(min(self.ends.values()), max(self.ends.values()) - 3 * BLOCK_SIZE))

    def _drain(self, until, final=False):
        while self.cursor + BLOCK_SIZE <= until or (final and self.cursor < until):
            n = min(BLOCK_SIZE, until - self.cursor)
            group = self.pending.pop(self.cursor // BLOCK_SIZE, {})
            if len(group) < len(self.sources):
                if (
                    not final
                    or until - self.cursor > BLOCK_SIZE * 2
                    or len(self.seen) < len(self.sources)
                ):
                    self.gaps += 1
                for source in self.sources:
                    if source not in group:
                        group[source] = np.zeros(n, dtype=np.float32)
            self.emit({k: v[:n] for k, v in group.items()})
            self.cursor += n

    def finish(self):
        self._drain(max(self.ends.values()), final=True)


class AudioRouter:
    """Os callbacks só enfileiram áudio. Uma thread alinha, grava e envia ao ASR."""

    def __init__(self, sources, feed, recorder=None, capacity=60):
        self.feed = feed
        self.recorder = recorder
        self.failed = False
        self.disk_error = False
        self.levels = dict.fromkeys(sources, 0.0)
        self.timeline = Timeline(sources, self._emit)
        self._queue = queue.Queue(maxsize=max(1, capacity))
        self._closed = False
        self._worker = threading.Thread(target=self._run, daemon=True, name="AudioRouter")

    @property
    def partial(self):
        return self.failed or self.disk_error or bool(self.timeline.gaps)

    def start(self):
        self._worker.start()

    def submit(self, source, data):
        if self._closed:
            return
        try:
            self._queue.put_nowait((source, monotonic(), data.copy()))
        except queue.Full:
            self.failed = True

    def _run(self):
        while (item := self._queue.get()) is not None:
            name, end, samples = item
            try:
                self.timeline.add(name, samples, end)
            except Exception:
                log.warning("audio_alignment_failed")
                self.failed = True
        self.timeline.finish()

    def _emit(self, blocks):
        for name, data in blocks.items():
            self.levels[name] = float(np.max(np.abs(data)))
        if self.recorder and not self.disk_error:
            try:
                self.recorder.write(blocks)
            except Exception:
                log.warning("recording_write_failed")
                self.disk_error = True
        try:
            self.feed(sum(blocks.values()) / len(blocks))
        except Exception:
            log.warning("live_feed_failed")
            self.failed = True

    def stop(self):
        self._closed = True
        self._queue.put(None)
        self._worker.join()
        if self.timeline.gaps:
            log.warning("audio_gaps", count=self.timeline.gaps)
