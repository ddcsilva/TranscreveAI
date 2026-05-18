"""Engine ASR baseado em faster-whisper. Encapsula chamada e materializacao."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Union

import numpy as np

from app.core.logging import get_logger
from app.transcription.model_manager import get_model_manager
from app.transcription.schemas import Segment, TranscriptionParams, Word

log = get_logger(__name__)

AudioInput = Union[Path, str, np.ndarray]

# VAD defaults do Silero conservadores (faster-whisper usa 2000ms por padrão)
_DEFAULT_VAD_PARAMS: dict[str, Any] = {
    "threshold": 0.5,
    "min_speech_duration_ms": 250,
    "min_silence_duration_ms": 2000,  # 500ms é muito agressivo — corta pausas naturais de fala
    "speech_pad_ms": 400,             # Padding adequado para não clipar início/fim de palavras
    "max_speech_duration_s": float("inf"),
}


def _resolve_device(device: str) -> str:
    """Resolve 'auto' para 'cuda' (se disponível) ou 'cpu'."""
    if device != "auto":
        return device
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def _resolve_compute_type(device: str, compute_type: str) -> str:
    """Resolve 'auto' para o tipo ótimo de acordo com hardware detectado.

    Estratégia por VRAM (CUDA):
    - >= 8 GB: bfloat16 (Ampere+) ou float16 — qualidade máxima
    - < 8 GB (ex: RTX 4050 6GB): int8_float16 — pesos em int8, ativações em fp16.
      Reduz VRAM pela metade (~3 GB para turbo) com degradação de WER negligenciável.
    CPU: int8 (4x mais rápido que float32 sem perda perceptível de qualidade).
    """
    if compute_type != "auto":
        return compute_type
    if device == "cuda":
        try:
            import torch
            if not torch.cuda.is_available():
                return "int8"
            vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            if vram_gb < 8.0:
                # GPUs com < 8 GB VRAM (ex: RTX 4050 6GB, RTX 3060 6GB):
                # int8_float16 usa ~metade do VRAM de float16 com qualidade similar.
                return "int8_float16"
            # >= 8 GB: usa precisão total — bfloat16 em Ampere+ (CC >= 8.0), float16 nas demais
            if torch.cuda.is_bf16_supported():
                return "bfloat16"
            return "float16"
        except ImportError:
            return "float16"
    return "int8"


class TranscriptionEngine:
    """Wrapper em torno de faster_whisper.WhisperModel / BatchedInferencePipeline."""

    def __init__(self, params: TranscriptionParams) -> None:
        self.params = params
        # Resolve "auto" uma vez por instância
        self._device = _resolve_device(params.device)
        self._compute_type = _resolve_compute_type(self._device, params.compute_type)

    def _load_model(self) -> Any:
        return get_model_manager().get(self.params.model, self._device, self._compute_type)

    def transcribe(
        self,
        audio_path: AudioInput,
        *,
        on_progress: Callable[[float, str], None] | None = None,
        on_segment: Callable[[Segment], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[list[Segment], dict[str, Any]]:
        """Executa transcricao. Retorna (segmentos materializados, info).

        Aceita caminho de arquivo (Path/str) ou numpy array float32 mono 16 kHz.
        ``info`` contem ``language``, ``language_probability``, ``duration``.
        Usa BatchedInferencePipeline quando batch_size > 1 (recomendado para GPU).
        ``is_cancelled``: se retornar True, a iteracao para e retorna segmentos parciais.
        """
        model = self._load_model()

        vad_filter = self.params.vad_enabled
        vad_parameters = _DEFAULT_VAD_PARAMS.copy() if vad_filter else None

        log.info(
            "transcribe_start",
            model=self.params.model,
            device=self._device,
            compute_type=self._compute_type,
            batch_size=self.params.batch_size,
            vad=vad_filter,
            language=self.params.language,
        )

        # faster-whisper aceita str/Path ou np.ndarray diretamente.
        audio_input: Any = audio_path if isinstance(audio_path, np.ndarray) else str(audio_path)

        # Parâmetros de qualidade compartilhados entre modos batched e sequencial
        common_kwargs: dict[str, Any] = {
            "language": self.params.language,
            "task": self.params.task,
            "beam_size": self.params.beam_size,
            "temperature": self.params.temperature,
            "compression_ratio_threshold": self.params.compression_ratio_threshold,
            "log_prob_threshold": self.params.log_prob_threshold,
            "no_speech_threshold": self.params.no_speech_threshold,
            "condition_on_previous_text": self.params.condition_on_previous_text,
            "word_timestamps": self.params.align_words,
        }
        if self.params.initial_prompt:
            common_kwargs["initial_prompt"] = self.params.initial_prompt

        # BatchedInferencePipeline: até 8x mais rápido em GPU quando batch_size > 1
        # É drop-in replacement de WhisperModel.transcribe() para o loop de segmentos
        if self.params.batch_size > 1:
            try:
                from faster_whisper import BatchedInferencePipeline  # import local: opcional
                batched = BatchedInferencePipeline(model=model)
                segments_iter, info = batched.transcribe(
                    audio_input,
                    batch_size=self.params.batch_size,
                    vad_filter=vad_filter,
                    vad_parameters=vad_parameters,
                    **common_kwargs,
                )
            except (ImportError, Exception) as e:
                # Fallback para modo sequencial se BatchedInferencePipeline falhar
                log.warning("batched_pipeline_unavailable_falling_back", error=str(e))
                segments_iter, info = model.transcribe(
                    audio_input,
                    vad_filter=vad_filter,
                    vad_parameters=vad_parameters,
                    **common_kwargs,
                )
        else:
            segments_iter, info = model.transcribe(
                audio_input,
                vad_filter=vad_filter,
                vad_parameters=vad_parameters,
                **common_kwargs,
            )

        duration = float(getattr(info, "duration", 0.0) or 0.0)
        info_dict: dict[str, Any] = {
            "language": getattr(info, "language", None),
            "language_probability": getattr(info, "language_probability", None),
            "duration": duration,
            # duration_after_vad: disponível quando VAD ativo; indica proporção de fala
            "duration_after_vad": getattr(info, "duration_after_vad", None),
        }

        materialized: list[Segment] = []
        for raw in segments_iter:  # iteracao = inferencia incremental (streaming)
            # Verifica cancelamento antes de processar — permite sair rapidamente
            # entre lotes quando BatchedInferencePipeline cede controle ao Python.
            if is_cancelled is not None and is_cancelled():
                break
            seg = _convert_segment(len(materialized), raw)
            materialized.append(seg)
            if on_segment is not None:
                on_segment(seg)  # _seg_cb em pipeline.py também verifica is_cancelled
            if on_progress is not None and duration > 0:
                pct = min(seg.end / duration, 0.999)
                on_progress(pct, f"{seg.end:.1f}s / {duration:.1f}s")

        if on_progress is not None:
            on_progress(1.0, "ok")

        log.info("transcribe_done", n_segments=len(materialized), duration=duration)
        return materialized, info_dict


def _convert_segment(index: int, raw: Any) -> Segment:
    words: list[Word] = []
    raw_words = getattr(raw, "words", None) or []
    for w in raw_words:
        words.append(
            Word(
                start=float(w.start),
                end=float(w.end),
                text=str(w.word),
                probability=float(w.probability) if getattr(w, "probability", None) else None,
            )
        )
    return Segment(
        index=index,
        start=float(raw.start),
        end=float(raw.end),
        text=str(raw.text).strip(),
        avg_logprob=float(raw.avg_logprob) if getattr(raw, "avg_logprob", None) is not None else None,
        no_speech_prob=float(raw.no_speech_prob)
        if getattr(raw, "no_speech_prob", None) is not None
        else None,
        # compression_ratio: > 2.4 indica texto repetitivo (possível alucinação)
        compression_ratio=float(raw.compression_ratio)
        if getattr(raw, "compression_ratio", None) is not None
        else None,
        words=words,
    )
