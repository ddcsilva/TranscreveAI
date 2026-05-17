"""Interface para busca semantica com FAISS (stub - implementacao futura).

Plano: chunkar texto -> embeddings (sentence-transformers ou modelo local) -> indice FAISS.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.transcription.schemas import TranscriptionResult


@dataclass(frozen=True)
class SearchHit:
    job_id: str
    segment_index: int
    text: str
    score: float


class SemanticIndex(Protocol):
    def index(self, job_id: str, result: TranscriptionResult) -> None: ...
    def search(self, query: str, k: int = 10) -> list[SearchHit]: ...


class NoopSemanticIndex:
    """Placeholder. Substituir por indice FAISS real quando habilitado."""

    def index(self, job_id: str, result: TranscriptionResult) -> None:
        return None

    def search(self, query: str, k: int = 10) -> list[SearchHit]:
        return []
