"""Pipeline hierárquico de sumarização: chunks → merge → resumo final."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from app.ai_pipeline.semantic_queue import SemanticJob
from app.chunking.chunker import SemanticChunk
from app.core.events import InsightProgressEvent, InsightStage
from app.core.logging import get_logger
from app.llm.base import LLMProvider
from app.prompts.chunk_summarizer import build_chunk_prompt
from app.prompts.final_summarizer import build_final_prompt
from app.prompts.merge_summarizer import build_merge_prompt

log = get_logger(__name__)

# Default: quantos chunk-summaries são mesclados em um único prompt de merge.
# Com MERGE_BATCH=4, 16 chunks são reduzidos em 2 rounds; 64 em 3 rounds.
# Configurável via SummarizationPipeline(merge_batch=...).
_DEFAULT_MERGE_BATCH = 4


@dataclass
class ChunkSummaryResult:
    """Resumo de um único SemanticChunk."""

    chunk_id: str
    session_id: str
    content: str
    model_used: str


@dataclass
class SummarizationResult:
    """Resultado completo do pipeline de sumarização para uma sessão."""

    session_id: str
    source_type: Literal["batch", "realtime"]
    chunk_summaries: list[ChunkSummaryResult]
    final_summary: str
    model_used: str


class SummarizationPipeline:
    """Pipeline assíncrono de sumarização hierárquica.

    Fluxo: chunks → summarize (concurrent) → tree-merge → final summary.

    Parâmetros
    ----------
    llm:
        Provider de linguagem (``OllamaClient`` ou qualquer ``LLMProvider``).
    max_concurrent:
        Máximo de chamadas LLM simultâneas (semáforo asyncio).
    model_name:
        Nome do modelo para preencher ``SummarizationResult.model_used``.
    on_progress:
        Callback opcional chamado a cada avanço. Nunca levanta exceção ao pipeline.
    """

    def __init__(
        self,
        llm: LLMProvider,
        *,
        max_concurrent: int = 2,
        model_name: str = "unknown",
        on_progress: Callable[[InsightProgressEvent], None] | None = None,
        merge_batch: int = _DEFAULT_MERGE_BATCH,
    ) -> None:
        self._llm = llm
        self._sem = asyncio.Semaphore(max_concurrent)
        self._model_name = model_name
        self._on_progress = on_progress
        self._merge_batch = max(2, int(merge_batch))

    # ── Ponto de entrada ────────────────────────────────────────────────────

    async def run(self, job: SemanticJob) -> SummarizationResult:
        """Executa o pipeline completo para um SemanticJob.

        Verifica ``job.cancel_event`` entre estágios.
        Levanta ``asyncio.CancelledError`` se cancelado.
        """
        n = len(job.chunks)
        log.info("pipeline.start", session_id=job.session_id, chunks=n, model=self._model_name)

        # ── Estágio 1: sumarizar cada chunk ──────────────────────────────────
        self._emit(job, "summarizing_chunks", 0.0, f"Sumarizando {n} trechos…")
        chunk_results = await self._summarize_chunks(job)
        self._check_cancelled(job)

        # ── Estágio 2: redução em árvore dos chunk-summaries ─────────────────
        self._emit(job, "merging", 0.6, "Mesclando resumos parciais…")
        summaries = [r.content for r in chunk_results]
        reduced = await self._tree_reduce(summaries, job)
        self._check_cancelled(job)

        # ── Estágio 3: resumo executivo final ────────────────────────────────
        self._emit(job, "finalizing", 0.85, "Gerando resumo executivo…")
        final = await self._finalize(reduced, job)

        self._emit(job, "done", 1.0, "Concluído.")
        log.info("pipeline.done", session_id=job.session_id, final_chars=len(final))

        return SummarizationResult(
            session_id=job.session_id,
            source_type=job.source_type,
            chunk_summaries=chunk_results,
            final_summary=final,
            model_used=self._model_name,
        )

    # ── Estágios internos ────────────────────────────────────────────────────

    async def _summarize_chunks(self, job: SemanticJob) -> list[ChunkSummaryResult]:
        """Sumariza todos os chunks com concorrência limitada pelo semáforo."""
        total = len(job.chunks)
        # Pre-aloca lista para preservar ordem mesmo com gather
        results: list[ChunkSummaryResult | None] = [None] * total
        done_count = 0

        async def _one(idx: int, chunk: SemanticChunk) -> None:
            nonlocal done_count
            if job.is_cancelled():
                return
            # Sinaliza imediatamente que o chunk entrou na fila (antes do semáforo)
            self._emit(
                job,
                "summarizing_chunks",
                max(0.01, (done_count / total) * 0.55),
                f"Aguardando LLM para trecho {idx + 1}/{total}…",
            )
            async with self._sem:
                if job.is_cancelled():
                    return
                prompt = build_chunk_prompt(chunk, idx + 1, total)
                content = await self._llm.chat(prompt)
            results[idx] = ChunkSummaryResult(
                chunk_id=chunk.chunk_id,
                session_id=job.session_id,
                content=content,
                model_used=self._model_name,
            )
            done_count += 1
            self._emit(
                job,
                "summarizing_chunks",
                (done_count / total) * 0.55,
                f"Trecho {done_count}/{total} sumarizado",
            )

        await asyncio.gather(*[_one(i, c) for i, c in enumerate(job.chunks)])
        return [r for r in results if r is not None]

    async def _tree_reduce(self, summaries: list[str], job: SemanticJob) -> list[str]:
        """Reduz a lista de summaries em batches de MERGE_BATCH até restar ≤ 1."""
        if len(summaries) <= 1:
            return summaries

        round_num = 0
        while len(summaries) > 1:
            if job.is_cancelled():
                raise asyncio.CancelledError("job cancelado durante merge")
            round_num += 1
            batches = [
                summaries[i : i + self._merge_batch]
                for i in range(0, len(summaries), self._merge_batch)
            ]
            new_summaries: list[str] = []
            for batch in batches:
                if len(batch) == 1:
                    new_summaries.append(batch[0])
                else:
                    async with self._sem:
                        merged = await self._llm.chat(build_merge_prompt(batch))
                    new_summaries.append(merged)
                    log.debug(
                        "pipeline.merge_batch",
                        session_id=job.session_id,
                        round=round_num,
                        batch_size=len(batch),
                    )
            summaries = new_summaries

        return summaries

    async def _finalize(self, summaries: list[str], job: SemanticJob) -> str:
        """Gera o resumo executivo final estruturado."""
        if not summaries:
            return "[sem conteúdo para sumarizar]"

        total_duration: float | None = None
        if job.chunks:
            total_duration = job.chunks[-1].end_seconds - job.chunks[0].start_seconds

        prompt = build_final_prompt(summaries, total_duration_sec=total_duration)
        async with self._sem:
            return await self._llm.chat(prompt)

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _check_cancelled(self, job: SemanticJob) -> None:
        if job.is_cancelled():
            raise asyncio.CancelledError(
                f"SemanticJob {job.id!r} cancelado (session={job.session_id!r})"
            )

    def _emit(
        self,
        job: SemanticJob,
        stage: InsightStage,
        progress: float,
        message: str = "",
    ) -> None:
        if self._on_progress is None:
            return
        try:
            self._on_progress(
                InsightProgressEvent(
                    session_id=job.session_id,
                    source_type=job.source_type,
                    stage=stage,
                    progress=min(1.0, max(0.0, progress)),
                    message=message,
                )
            )
        except Exception:  # noqa: BLE001 — callback nunca deve crashar o pipeline
            pass
