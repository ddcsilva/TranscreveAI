"""Teste acústico opcional da captura dupla com o microfone e a saída padrão."""

from __future__ import annotations

import argparse
import time
import wave
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from app.database.connection import get_connection
from app.database.library import RATE, Preferences, media_paths
from app.database.realtime_repo import RealtimeRepository
from app.providers.base import RealtimeProvider
from app.realtime.capture import BLOCK_SIZE
from app.realtime.realtime_pipeline import RealtimePipeline
from app.transcription.schemas import TranscriptionParams

MARKERS = (0.6, 1.85, 3.1, 4.35)


class Meter(RealtimeProvider):
    """Substitui apenas o reconhecimento. Não armazena nem transmite a mistura."""

    name = "local"

    def start(self):
        self.samples = 0

    def feed_audio(self, samples):
        self.samples += len(samples)

    def stop(self):
        pass


def make_probe():
    # Varredura curta e suave. O intervalo entre pulsos evita confundir ecos.
    t = np.arange(round(0.095 * RATE)) / RATE
    pulse = np.sin(2 * np.pi * (780 * t + 7250 * t**2)) * np.sin(np.pi * t / t[-1]) ** 2
    signal = np.zeros(5 * RATE, dtype=np.float32)
    for when in MARKERS:
        start = round(when * RATE)
        signal[start : start + len(pulse)] = 0.035 * pulse
    return signal, pulse


def find_markers(data, pulse):
    if len(data) < round((MARKERS[-1] + 0.1) * RATE):
        raise ValueError("Faixa incompleta.")
    scores = np.abs(np.correlate(data, pulse, mode="valid"))
    peaks = []
    for when in MARKERS:
        left = round((when - 0.35) * RATE)
        window = scores[left : round((when + 0.88) * RATE)]
        peak = left + int(window.argmax())
        energy = np.linalg.norm(data[peak : peak + len(pulse)]) * np.linalg.norm(pulse)
        if scores[peak] <= max(0.08 * energy, 10 * np.median(window)):
            raise ValueError("Sinal de teste insuficiente. Confira o microfone e os alto-falantes.")
        peaks.append(peak)
    if np.max(np.abs(np.diff(peaks) - np.diff(MARKERS) * RATE)) > BLOCK_SIZE:
        raise ValueError("Intervalos inconsistentes entre os pulsos.")
    return np.array(peaks)


def read_track(path, samples):
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Formato inesperado.")
        data = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    if len(data) != samples:
        raise ValueError("Duração das faixas diferente da mistura.")
    return data.astype(np.float64) / 32768


def measure(directory, speaker):
    signal, pulse = make_probe()
    meter = Meter("probe", lambda _: None)
    with closing(get_connection(directory / "check.sqlite3")) as conn:
        Preferences(str(directory / "tracks")).save(conn)
        pipeline = RealtimePipeline(
            TranscriptionParams(),
            lambda _: None,
            session_id=meter.session_id,
            source="mix",
            record=True,
            provider=meter,
            repository=RealtimeRepository(conn),
        )
        pipeline.start()
        try:
            time.sleep(0.16)
            speaker.play(signal, samplerate=RATE)
            time.sleep(0.18)
        finally:
            status = pipeline.stop()
        if status != "finished":
            raise RuntimeError("A captura foi parcial. Verifique os dispositivos.")
        paths = media_paths(conn, pipeline.session_id)
        mic = read_track(paths["mic"], meter.samples)
        system = read_track(paths["loopback"], meter.samples)
        if np.array_equal(mic, system):
            raise ValueError("As faixas são idênticas. Verifique a seleção do microfone.")
        offsets = find_markers(mic, pulse) - find_markers(system, pulse)
        print(f"{meter.samples} amostras por faixa a {RATE} Hz.")
        print("Microfone menos sistema (ms)", [round(v * 1000 / RATE, 2) for v in offsets.tolist()])
        if np.max(np.abs(offsets)) > BLOCK_SIZE:
            raise ValueError("Diferença superior a um bloco de 100 ms.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--record",
        action="store_true",
        help="Autorizar gravação temporária de ambas as fontes e reprodução de quatro pulsos.",
    )
    if not parser.parse_args().record:
        parser.error(
            "Use --record somente em ambiente autorizado, com alto-falantes e volume baixo."
        )
    try:
        import soundcard as sc

        with TemporaryDirectory(prefix="transcreveai-test-") as tmp:
            measure(Path(tmp).resolve(), sc.default_speaker())
    except (ImportError, OSError, RuntimeError, ValueError, wave.Error) as error:
        parser.exit(1, f"Falha no teste de áudio. {error}\n")
    print("Teste concluído. Os arquivos temporários foram removidos.")


if __name__ == "__main__":
    main()
