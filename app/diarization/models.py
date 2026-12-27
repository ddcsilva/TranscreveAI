"""Modelos públicos do sherpa-onnx. Somente pesos verificados entram no cache."""

from __future__ import annotations

import hashlib
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from app.core.config import get_settings

_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
_SEGMENTATION = "sherpa-onnx-pyannote-segmentation-3-0"
_ARCHIVE_SHA = "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488"
_MODEL_SHA = "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"
_EMBEDDING = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
_EMBEDDING_SHA = "f1ee61be04000b50392a63442e5dd9feaea7e81dddd494d3647cf1c3d88a1498"


def _valid(path: Path, digest: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def _download(url: str, path: Path, digest: str, limit: int) -> None:
    size = 0
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
        response.raise_for_status()
        with path.open("wb") as out:
            for chunk in response.iter_bytes(65536):
                size += len(chunk)
                if size > limit:
                    raise ValueError("Modelo excedeu o tamanho previsto.")
                out.write(chunk)
    if not _valid(path, digest):
        raise ValueError("Falha na verificação SHA-256 do modelo de diarização.")


def prepare_models() -> tuple[Path, Path]:
    """Baixa uma vez, com substituição atômica e sem extrair caminhos do arquivo tar."""
    base = get_settings().models_dir or Path.home() / ".cache" / "transcreveai"
    cache = base / "diarization"
    cache.mkdir(parents=True, exist_ok=True)
    segmentation = cache / f"{_SEGMENTATION}.onnx"
    embedding = cache / _EMBEDDING
    with TemporaryDirectory(dir=cache) as temp:
        tmp = Path(temp)
        if not _valid(segmentation, _MODEL_SHA):
            archive = tmp / "segmentation.tar.bz2"
            _download(
                f"{_RELEASES}/speaker-segmentation-models/{_SEGMENTATION}.tar.bz2",
                archive,
                _ARCHIVE_SHA,
                8_000_000,
            )
            with tarfile.open(archive, "r:bz2") as bundle:
                for name in ("model.onnx", "LICENSE"):
                    stream = bundle.extractfile(f"{_SEGMENTATION}/{name}")
                    if stream is None:
                        raise ValueError("Pacote de segmentação incompleto.")
                    with stream:
                        (tmp / name).write_bytes(stream.read())
            if not _valid(tmp / "model.onnx", _MODEL_SHA):
                raise ValueError("Modelo de segmentação inválido.")
            (tmp / "LICENSE").replace(cache / "LICENSE-pyannote")
            (tmp / "model.onnx").replace(segmentation)
        if not _valid(embedding, _EMBEDDING_SHA):
            # A grafia "recongition" é a da release original.
            _download(
                f"{_RELEASES}/speaker-recongition-models/{_EMBEDDING}",
                tmp / _EMBEDDING,
                _EMBEDDING_SHA,
                40_000_000,
            )
            (tmp / _EMBEDDING).replace(embedding)
    return segmentation, embedding


if __name__ == "__main__":
    for model in prepare_models():
        print(model)
