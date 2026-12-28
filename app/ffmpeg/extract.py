"""Extrai audio mono 16 kHz PCM (WAV) - formato canonico para Whisper/Silero."""

from __future__ import annotations

import subprocess
from pathlib import Path

from app.core.logging import get_logger

from . import FFmpegError, _require

log = get_logger(__name__)

TARGET_SAMPLE_RATE = 16000
TARGET_CHANNELS = 1

# Normalização LUFS (EBU R128): -16 LUFS integrado, LRA 11, true peak -1.5 dBTP.
# Melhora reconhecimento em áudios muito silenciosos ou com picos excessivos.
_LOUDNORM_FILTER = "loudnorm=I=-16:LRA=11:TP=-1.5"


def extract_to_wav(
    input_path: Path | str,
    output_path: Path | str,
    sample_rate: int = TARGET_SAMPLE_RATE,
    channels: int = TARGET_CHANNELS,
    overwrite: bool = True,
    normalize_loudness: bool = False,
    timeout_sec: int = 600,  # 3600s era excessivo para app desktop; 10min é suficiente
) -> Path:
    """Extrai/normaliza o audio para WAV PCM s16le mono 16 kHz.

    Args:
        normalize_loudness: Se True, aplica filtro loudnorm (EBU R128) antes de salvar.
                            Melhora transcrição de áudios muito baixos ou muito altos.
        timeout_sec: Limite em segundos para o processo FFmpeg. Padrão: 600s (10min).
    """
    inp = Path(input_path)
    out = Path(output_path)
    if not inp.is_file():
        raise FFmpegError(f"Arquivo não encontrado: {inp}")
    out.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = _require("ffmpeg")

    # Em silêncio, o loudnorm de alguns builds do FFmpeg no Windows produz
    # valores não finitos. Em PCM inteiro eles podem virar sinal máximo negativo.
    audio_filter = []
    if normalize_loudness:
        finite = "aeval=exprs='if(isnan(val(ch))+isinf(val(ch)),0,val(ch))':channel_layout=same"
        audio_filter = ["-af", f"{_LOUDNORM_FILTER},aresample={sample_rate}:osf=dbl,{finite}"]

    cmd = [
        ffmpeg,
        "-y" if overwrite else "-n",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file",
        "-i",
        str(inp.resolve()),
        "-vn",
        "-ac",
        str(channels),
        "-ar",
        str(sample_rate),
        *audio_filter,
        "-acodec",
        "pcm_s16le",
        "-f",
        "wav",
        str(out),
    ]
    log.info("ffmpeg_extract_start", input=str(inp), output=str(out), normalize=normalize_loudness)
    try:
        subprocess.run(
            cmd, capture_output=True, text=True, errors="replace", check=True, timeout=timeout_sec
        )
    except subprocess.TimeoutExpired as e:
        raise FFmpegError(
            f"A extração do áudio de {inp.name} passou de {timeout_sec // 60} minutos."
        ) from e
    except subprocess.CalledProcessError as e:
        detail = (e.stderr or "").strip()[-300:]
        raise FFmpegError(f"Não foi possível extrair o áudio. {detail}") from e
    log.info("ffmpeg_extract_done", output=str(out))
    return out
