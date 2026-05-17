from __future__ import annotations

from app.core.runtime import resolve_compute_type, resolve_device, RuntimeInfo


def _runtime(cuda: bool = False) -> RuntimeInfo:
    return RuntimeInfo(
        cuda_available=cuda,
        cuda_device_count=1 if cuda else 0,
        cuda_device_name="Test GPU" if cuda else None,
        ffmpeg_path="/usr/bin/ffmpeg",
        ffprobe_path="/usr/bin/ffprobe",
    )


def test_resolve_device_auto_no_cuda() -> None:
    assert resolve_device("auto", _runtime(cuda=False)) == "cpu"


def test_resolve_device_auto_with_cuda() -> None:
    assert resolve_device("auto", _runtime(cuda=True)) == "cuda"


def test_resolve_device_cuda_fallback() -> None:
    # Pediu cuda mas nao tem -> volta para cpu
    assert resolve_device("cuda", _runtime(cuda=False)) == "cpu"


def test_resolve_device_cpu_forced() -> None:
    assert resolve_device("cpu", _runtime(cuda=True)) == "cpu"


def test_resolve_compute_type_auto_for_cuda() -> None:
    assert resolve_compute_type("auto", "cuda") == "float16"


def test_resolve_compute_type_auto_for_cpu() -> None:
    assert resolve_compute_type("auto", "cpu") == "int8"


def test_resolve_compute_type_explicit_preserved() -> None:
    assert resolve_compute_type("int8_float16", "cuda") == "int8_float16"
