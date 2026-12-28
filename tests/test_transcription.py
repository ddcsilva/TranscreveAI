"""Testes unitários para engine de transcrição, model_manager e pipeline."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.transcription.engine import (
    _DEFAULT_VAD_PARAMS,
    TranscriptionEngine,
    _resolve_compute_type,
    _resolve_device,
)
from app.transcription.model_manager import ModelManager
from app.transcription.schemas import (
    Segment,
    TranscriptionParams,
    TranscriptionResult,
)
from app.transcription.segmentation import VadConfig, VadService

# ---------------------------------------------------------------------------
# _resolve_device
# ---------------------------------------------------------------------------


def test_resolve_device_passthrough_cuda() -> None:
    assert _resolve_device("cuda") == "cuda"


def test_resolve_device_passthrough_cpu() -> None:
    assert _resolve_device("cpu") == "cpu"


def test_resolve_device_auto_no_cuda_falls_back_to_cpu() -> None:
    with patch("app.transcription.engine.detect_cuda", return_value=(False, 0, None)):
        result = _resolve_device("auto")
    assert result == "cpu"


# ---------------------------------------------------------------------------
# _resolve_compute_type
# ---------------------------------------------------------------------------


def test_resolve_compute_type_passthrough() -> None:
    assert _resolve_compute_type("cuda", "float16") == "float16"
    assert _resolve_compute_type("cpu", "int8") == "int8"


def test_resolve_compute_type_auto_cpu() -> None:
    assert _resolve_compute_type("cpu", "auto") == "int8"


def test_resolve_compute_type_auto_cuda_no_torch() -> None:
    """Sem torch, auto+cuda deve devolver float16 como fallback."""
    with patch.dict("sys.modules", {"torch": None}):
        result = _resolve_compute_type("cuda", "auto")
    assert result == "float16"


def test_resolve_compute_type_auto_cuda_low_vram() -> None:
    """GPUs com < 8 GB VRAM (ex: RTX 4050 6GB) devem usar int8_float16."""
    mock_torch = MagicMock()
    mock_torch.cuda.is_available.return_value = True
    mock_torch.cuda.get_device_properties.return_value.total_memory = 6 * 1024**3  # 6 GB
    with patch.dict("sys.modules", {"torch": mock_torch}):
        result = _resolve_compute_type("cuda", "auto")
    assert result == "int8_float16"


def test_resolve_compute_type_auto_cuda_high_vram_ampere() -> None:
    """GPUs com >= 8 GB VRAM e suporte bfloat16 (Ampere+) devem usar bfloat16."""
    mock_torch = MagicMock()
    mock_torch.cuda.is_available.return_value = True
    mock_torch.cuda.get_device_properties.return_value.total_memory = 12 * 1024**3  # 12 GB
    mock_torch.cuda.is_bf16_supported.return_value = True
    with patch.dict("sys.modules", {"torch": mock_torch}):
        result = _resolve_compute_type("cuda", "auto")
    assert result == "bfloat16"


# ---------------------------------------------------------------------------
# TranscriptionParams — defaults de produção
# ---------------------------------------------------------------------------


def test_transcription_params_default_model_is_turbo() -> None:
    """Modelo padrão deve ser 'turbo' — 8x mais rápido que large-v3."""
    params = TranscriptionParams()
    assert params.model == "turbo"


def test_transcription_params_default_device_is_auto() -> None:
    params = TranscriptionParams()
    assert params.device == "auto"


def test_transcription_params_default_compute_type_is_auto() -> None:
    params = TranscriptionParams()
    assert params.compute_type == "auto"


def test_transcription_params_vad_enabled_by_default() -> None:
    params = TranscriptionParams()
    assert params.vad_enabled is True


def test_transcription_params_condition_on_previous_text_enabled() -> None:
    """condition_on_previous_text=True melhora coerência entre segmentos."""
    params = TranscriptionParams()
    assert params.condition_on_previous_text is True


def test_transcription_params_temperature_is_tuple() -> None:
    """Temperature deve ser tupla para fallback automático."""
    params = TranscriptionParams()
    assert isinstance(params.temperature, tuple)
    assert 0.0 in params.temperature


def test_transcription_params_compression_ratio_threshold() -> None:
    params = TranscriptionParams()
    assert params.compression_ratio_threshold == 2.4


def test_transcription_params_no_speech_threshold() -> None:
    params = TranscriptionParams()
    assert params.no_speech_threshold == 0.6


# ---------------------------------------------------------------------------
# VadConfig — defaults conservadores
# ---------------------------------------------------------------------------


def test_vad_config_min_silence_ms_not_aggressive() -> None:
    """500ms era muito agressivo. Padrão correto deve ser >= 1000ms."""
    config = VadConfig()
    assert config.min_silence_ms >= 1000, (
        f"min_silence_ms={config.min_silence_ms} é muito agressivo "
        f"(causa cortes em pausas naturais de fala)"
    )


def test_vad_config_speech_pad_ms_adequate() -> None:
    """200ms não cobria início/fim de palavras. Mínimo recomendado: 300ms."""
    config = VadConfig()
    assert config.speech_pad_ms >= 300, (
        f"speech_pad_ms={config.speech_pad_ms} muito curto — pode clipar início de palavras"
    )


def test_vad_service_to_fw_parameters_includes_all_silero_params() -> None:
    """to_fw_parameters() deve expor todos os parâmetros Silero VAD relevantes."""
    service = VadService()
    params = service.to_fw_parameters()
    assert params is not None
    required_keys = {
        "threshold",
        "min_speech_duration_ms",
        "min_silence_duration_ms",
        "speech_pad_ms",
    }
    assert required_keys.issubset(params.keys()), (
        f"Parâmetros ausentes: {required_keys - params.keys()}"
    )


def test_vad_service_disabled_returns_none() -> None:
    service = VadService(VadConfig(enabled=False))
    assert service.to_fw_parameters() is None


# ---------------------------------------------------------------------------
# DEFAULT_VAD_PARAMS (engine)
# ---------------------------------------------------------------------------


def test_default_vad_params_not_aggressive() -> None:
    """VAD hardcoded no engine não deve usar 500ms de silêncio mínimo."""
    assert _DEFAULT_VAD_PARAMS["min_silence_duration_ms"] >= 1000


def test_default_vad_params_has_speech_pad() -> None:
    assert _DEFAULT_VAD_PARAMS.get("speech_pad_ms", 0) >= 300


# ---------------------------------------------------------------------------
# ModelManager — cache singleton
# ---------------------------------------------------------------------------


def test_model_manager_caches_model() -> None:
    """O mesmo (name, device, compute_type) não deve recarregar o modelo."""
    manager = ModelManager()
    fake_model = MagicMock()

    with patch("faster_whisper.WhisperModel", return_value=fake_model) as mock_cls:
        m1 = manager.get("tiny", "cpu", "int8")
        m2 = manager.get("tiny", "cpu", "int8")

    assert m1 is m2
    # WhisperModel deve ser instanciado apenas UMA vez
    mock_cls.assert_called_once()


def test_model_manager_different_keys_load_separately() -> None:
    manager = ModelManager()
    fake_a = MagicMock()
    fake_b = MagicMock()

    with patch("faster_whisper.WhisperModel", side_effect=[fake_a, fake_b]):
        ma = manager.get("tiny", "cpu", "int8")
        mb = manager.get("base", "cpu", "int8")

    assert ma is not mb


def test_model_manager_clear_removes_cache() -> None:
    manager = ModelManager()
    fake = MagicMock()

    with patch("faster_whisper.WhisperModel", return_value=fake):
        manager.get("tiny", "cpu", "int8")
        assert len(manager._cache) == 1
        manager.clear()
        assert len(manager._cache) == 0


# ---------------------------------------------------------------------------
# Pipeline — limpeza do WAV temporário em exceção
# ---------------------------------------------------------------------------


def test_pipeline_cleans_tmp_wav_on_transcription_error(tmp_path: Path) -> None:
    """O WAV temporário deve ser deletado mesmo quando a transcrição falha."""
    from app.transcription.pipeline import OfflinePipeline
    from app.transcription.schemas import TranscriptionParams

    # Cria um arquivo WAV fake que simula o temporário
    produced = []

    def extract(_source, path, **kwargs):
        path.write_bytes(b"RIFF fake")
        produced.append(path)

    params = TranscriptionParams(model="tiny", device="cpu", compute_type="int8")
    pipeline = OfflinePipeline(params)

    with (
        patch("app.transcription.pipeline.probe") as mock_probe,
        patch("app.transcription.pipeline.extract_to_wav", side_effect=extract),
        patch("app.transcription.pipeline.TranscriptionEngine") as mock_engine_cls,
        patch("app.transcription.pipeline.get_settings") as mock_settings,
    ):
        mock_settings.return_value.tmp_dir = tmp_path
        mock_probe.return_value = MagicMock(duration_sec=5.0)
        mock_engine = MagicMock()
        mock_engine.transcribe.side_effect = RuntimeError("simulação de falha")
        mock_engine_cls.return_value = mock_engine

        with pytest.raises(RuntimeError, match="simulação de falha"):
            pipeline.run("job123", tmp_path / "audio.mp3")

    # O arquivo WAV deve ter sido deletado pelo bloco finally
    assert len(produced) == 1 and not produced[0].exists(), (
        "WAV temporário não foi limpo após exceção!"
    )


def test_pipeline_cleans_tmp_wav_on_success(tmp_path: Path) -> None:
    """O WAV temporário deve ser deletado também no caminho feliz."""
    from app.transcription.pipeline import OfflinePipeline
    from app.transcription.schemas import MediaInfo

    produced = []

    def extract(_source, path, **kwargs):
        path.write_bytes(b"RIFF fake")
        produced.append(path)

    params = TranscriptionParams(model="tiny", device="cpu", compute_type="int8")
    pipeline = OfflinePipeline(params)

    fake_media = MediaInfo(
        path=str(tmp_path / "audio.mp3"),
        duration_sec=3.0,
        sample_rate=16000,
        channels=1,
        codec="mp3",
    )

    with (
        patch("app.transcription.pipeline.probe", return_value=fake_media),
        patch("app.transcription.pipeline.extract_to_wav", side_effect=extract),
        patch("app.transcription.pipeline.TranscriptionEngine") as mock_engine_cls,
        patch("app.transcription.pipeline.get_settings") as mock_settings,
    ):
        mock_settings.return_value.tmp_dir = tmp_path
        mock_engine = MagicMock()
        mock_engine.transcribe.return_value = (
            [],
            {
                "language": "pt",
                "language_probability": 0.99,
                "duration": 3.0,
                "duration_after_vad": 2.5,
            },
        )
        mock_engine_cls.return_value = mock_engine

        result = pipeline.run("job456", tmp_path / "audio.mp3")

    assert len(produced) == 1 and not produced[0].exists(), (
        "WAV temporário não foi limpo após sucesso!"
    )
    assert isinstance(result, TranscriptionResult)


# ---------------------------------------------------------------------------
# Segment — compression_ratio capturado
# ---------------------------------------------------------------------------


def test_segment_has_compression_ratio_field() -> None:
    seg = Segment(
        index=0,
        start=0.0,
        end=2.5,
        text="Teste",
        compression_ratio=1.8,
    )
    assert seg.compression_ratio == 1.8


def test_segment_compression_ratio_optional() -> None:
    seg = Segment(index=0, start=0.0, end=1.0, text="ok")
    assert seg.compression_ratio is None


# ---------------------------------------------------------------------------
# Engine.transcribe — is_cancelled interrompe o loop antecipadamente
# ---------------------------------------------------------------------------


def test_engine_transcribe_is_cancelled_breaks_loop_early() -> None:
    """is_cancelled=True deve interromper a iteração antes de processar todos os segmentos."""
    from app.transcription.engine import TranscriptionEngine

    params = TranscriptionParams(model="tiny", device="cpu", compute_type="int8", batch_size=1)

    # Simula 3 segmentos, mas is_cancelled retorna True antes do 2º
    cancelled_after: list[int] = []

    def is_cancelled() -> bool:
        # Cancela após o primeiro segmento ser retornado pelo iterador
        return len(cancelled_after) >= 1

    raw_seg = MagicMock()
    raw_seg.start = 0.0
    raw_seg.end = 1.0
    raw_seg.text = "seg"
    raw_seg.avg_logprob = -0.2
    raw_seg.no_speech_prob = 0.01
    raw_seg.compression_ratio = 1.5
    raw_seg.words = []

    def tracking_iter():
        for i in range(3):
            cancelled_after.append(i)
            yield raw_seg

    fake_model = MagicMock()
    fake_info = MagicMock()
    fake_info.language = "pt"
    fake_info.language_probability = 0.99
    fake_info.duration = 3.0
    fake_info.duration_after_vad = 2.5
    fake_model.transcribe.return_value = (tracking_iter(), fake_info)

    engine = TranscriptionEngine(params)
    engine._device = "cpu"
    engine._compute_type = "int8"

    with patch.object(engine, "_load_model", return_value=fake_model):
        segments, info = engine.transcribe(
            "fake.wav",
            is_cancelled=is_cancelled,
        )

    # Deve ter processado no máximo 1 segmento antes de parar
    assert len(segments) <= 1, (
        f"is_cancelled não interrompeu o loop: {len(segments)} segmentos processados"
    )


@pytest.mark.parametrize("cancel", [False, True])
def test_cleans_partial_extraction(tmp_path, monkeypatch, cancel):
    from app.core.config import Settings
    from app.transcription import pipeline
    from app.transcription.schemas import MediaInfo

    cfg = Settings(_env_file=None, data_dir=tmp_path)
    cfg.ensure_dirs()
    monkeypatch.setattr(pipeline, "get_settings", lambda: cfg)
    monkeypatch.setattr(pipeline, "probe", lambda _: MediaInfo(path="demo.wav"))
    captured = []

    def extract(source, path, **kwargs):
        assert path.is_relative_to(cfg.tmp_dir)
        path.write_bytes(b"partial")
        captured.append(path)
        if not cancel:
            raise OSError("interrompido")

    monkeypatch.setattr(pipeline, "extract_to_wav", extract)
    with pytest.raises(pipeline.CancelledError if cancel else OSError):
        pipeline.OfflinePipeline(TranscriptionParams()).run(
            "../job", "demo.wav", is_cancelled=lambda: bool(captured)
        )
    assert captured and not list(cfg.tmp_dir.iterdir())


def test_speaker_by_total_overlap():
    from app.diarization.diarizer import _assign_speaker

    turns = [(0, 2, "A"), (2, 5, "B"), (5, 7, "A")]
    assert _assign_speaker(0, 7, turns) == "A"
    assert _assign_speaker(2, 6, turns) == "B"
    assert _assign_speaker(7, 8, turns) is None


# ---------------------------------------------------------------------------
# Frases em lote, memória da GPU e mensagens de erro
# ---------------------------------------------------------------------------


def test_batched_mode_asks_for_sentence_timestamps(monkeypatch) -> None:
    """Sem marcas de tempo, o lote devolve blocos de até 30 s em vez de frases."""
    import faster_whisper

    batched = MagicMock()
    batched.return_value.transcribe.return_value = (iter(()), MagicMock(duration=0.0))
    monkeypatch.setattr(faster_whisper, "BatchedInferencePipeline", batched)
    engine = TranscriptionEngine(TranscriptionParams(device="cpu", batch_size=8))
    monkeypatch.setattr(engine, "_load_model", MagicMock())
    engine.transcribe(Path("fala.wav"))
    assert batched.return_value.transcribe.call_args.kwargs["without_timestamps"] is False


def test_gpu_out_of_memory_frees_cache_before_using_cpu() -> None:
    manager = ModelManager()
    old, new = MagicMock(), MagicMock()
    with (
        patch("app.transcription.model_manager.load_cublas"),
        patch(
            "faster_whisper.WhisperModel",
            side_effect=[old, RuntimeError("CUDA out of memory"), new],
        ),
    ):
        manager.get("turbo", "cuda", "float16")
        assert manager.get("large-v3", "cuda", "float16") is new
    assert old not in manager._cache.values()


def test_gpu_out_of_memory_does_not_retry_on_every_chunk() -> None:
    manager = ModelManager()
    cpu = MagicMock()
    oom = RuntimeError("CUDA out of memory")
    with (
        patch("app.transcription.model_manager.load_cublas"),
        patch("faster_whisper.WhisperModel", side_effect=[oom, oom, cpu]) as cls,
    ):
        for _ in range(3):
            assert manager.get("large-v3", "cuda", "float16") is cpu
    assert cls.call_count == 3
