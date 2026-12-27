"""Reprodução incremental com um cursor para todas as fontes."""

from __future__ import annotations

import subprocess
import threading
from contextlib import ExitStack, contextmanager

import numpy as np

from app.database.library import RATE


@contextmanager
def decode(path, position):
    if not path.is_file():
        raise FileNotFoundError("Mídia indisponível.")
    with subprocess.Popen(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-ss",
            str(position),
            "-i",
            str(path.resolve()),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-f",
            "f32le",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.kill()


def mix(sources, gains):
    """Completar com silêncio uma faixa interrompida antes da outra."""
    length = max(map(len, sources.values()))
    result = np.zeros(length, dtype=np.float32)
    for source, data in sources.items():
        result[: len(data)] += data * gains.get(source, 1.0)
    return np.clip(result, -1, 1)


class Player:
    def __init__(self, paths):
        self.paths = paths
        self.gains = {name: 1.0 for name in paths}
        self.position = 0.0
        self.error = ""
        self._stop = threading.Event()
        self._worker = None

    @property
    def playing(self):
        return self._worker is not None and self._worker.is_alive()

    def play(self, position=None):
        self.pause()
        if position is not None:
            self.position = max(0, position)
        self.error = ""
        self._stop = threading.Event()
        self._worker = threading.Thread(
            target=self._run, args=(self._stop, self.position), daemon=True
        )
        self._worker.start()

    def pause(self):
        self._stop.set()

    def _run(self, stop, start):
        try:
            import sounddevice as sd

            with ExitStack() as stack:
                streams = {
                    name: stack.enter_context(decode(path, start))
                    for name, path in self.paths.items()
                }
                if stop.is_set():
                    return
                output = stack.enter_context(
                    sd.OutputStream(channels=1, samplerate=RATE, dtype="float32", latency="low")
                )
                samples = 0
                while not stop.is_set():
                    frames = {
                        name: np.frombuffer(proc.stdout.read(4 * 800), dtype="<f4")
                        for name, proc in streams.items()
                    }
                    if stop.is_set():
                        break
                    audio = mix(frames, self.gains)
                    if not len(audio):
                        if any(proc.wait() != 0 for proc in streams.values()):
                            raise ValueError("Mídia inválida")
                        if not stop.is_set():
                            self.position = 0
                        break
                    output.write(audio)
                    samples += len(audio)
                    if not stop.is_set():
                        self.position = start + samples / RATE
        except Exception:
            if not stop.is_set():
                self.error = "Não foi possível reproduzir. Verifique a mídia e a saída de áudio."
