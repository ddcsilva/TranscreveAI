"""Sumarizacao via IA: OllamaSummarizer (async) + NoopSummarizer (legado/testes)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Literal, Protocol, runtime_checkable

from app.chunking.chunker import SemanticChunker
from app.core.events import InsightProgressEvent
from app.transcription.schemas import TranscriptionResult


@runtime_checkable
class Summarizer(Protocol):
    """Interface assíncrona para sumarizadores de transcricoes."""

    async def summarize(
        self,
        result: TranscriptionResult,
        session_id: str,
        source_type: Literal["batch", "realtime"] = "batch",
    ) -> str: ...


class OllamaSummarizer:
    """Sumarizador hierarquico usando OllamaClient local via pipeline async.

    Fluxo: TranscriptionResult → SemanticChunker → SummarizationPipeline → str
    """

    def __init__(
        self,
        llm: object,  # LLMProvider — evita import circular em runtime
        *,
        max_concurrent: int = 2,
        model_name: str = "unknown",
        on_progress: Callable[[InsightProgressEvent], None] | None = None,
        target_tokens: int = 1500,
        max_tokens: int = 2000,
        overlap_tokens: int = 150,
    ) -> None:
        from app.ai_pipeline.pipeline import SummarizationPipeline

        self._pipeline = SummarizationPipeline(
            llm,  # type: ignore[arg-type]
            max_concurrent=max_concurrent,
            model_name=model_name,
            on_progress=on_progress,
        )
        self._chunker = SemanticChunker(
            target_tokens=target_tokens,
            max_tokens=max_tokens,
            overlap_tokens=overlap_tokens,
        )

    async def summarize(
        self,
        result: TranscriptionResult,
        session_id: str,
        source_type: Literal["batch", "realtime"] = "batch",
    ) -> str:
        """Sumariza uma TranscriptionResult completa usando o pipeline hierarquico."""
        from app.ai_pipeline.semantic_queue import SemanticJob

        chunks = self._chunker.chunk(result, session_id)
        if not chunks:
            return "[sem conteudo para sumarizar]"

        job = SemanticJob(
            id=uuid.uuid4().hex,
            session_id=session_id,
            source_type=source_type,
            chunks=chunks,
        )
        pipeline_result = await self._pipeline.run(job)
        return pipeline_result.final_summary


class NoopSummarizer:
    """Stub legado para testes e fallback quando LLM nao esta disponivel."""

    async def summarize(
        self,
        result: TranscriptionResult,
        session_id: str,
        source_type: Literal["batch", "realtime"] = "batch",
    ) -> str:
        n = len(result.segments)
        return f"[stub] {n} segmentos. Sumarizacao nao implementada."
