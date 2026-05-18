"""Testes para prompts, SummarizationPipeline e OllamaSummarizer."""
from __future__ import annotations

import asyncio
import threading
from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.ai.summarization import NoopSummarizer, OllamaSummarizer
from app.ai_pipeline.pipeline import SummarizationPipeline
from app.ai_pipeline.semantic_queue import SemanticJob, SemanticJobQueue
from app.chunking.chunker import SemanticChunk
from app.core.events import InsightProgressEvent
from app.prompts.chunk_summarizer import build_chunk_prompt
from app.prompts.final_summarizer import build_final_prompt
from app.prompts.merge_summarizer import build_merge_prompt
from app.transcription.schemas import MediaInfo, Segment, TranscriptionParams, TranscriptionResult


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_chunk(idx: int, session_id: str = "sess", tokens: int = 200) -> SemanticChunk:
    return SemanticChunk(
        chunk_id=f"chunk_{session_id}_{idx:03d}",
        session_id=session_id,
        start_seconds=float(idx * 30),
        end_seconds=float((idx + 1) * 30),
        text=f"Conteúdo do trecho {idx}. " * 20,
        token_count=tokens,
        segment_indices=[idx],
    )


def _make_llm(response: str = "resumo do trecho") -> MagicMock:
    """Cria mock de LLMProvider com chat() retornando response."""
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=response)
    return llm


def _make_result(n_segments: int = 5) -> TranscriptionResult:
    segments = [
        Segment(
            index=i,
            start=float(i * 10),
            end=float((i + 1) * 10),
            text=f"Segmento {i} com bastante texto para gerar tokens suficientes. " * 10,
        )
        for i in range(n_segments)
    ]
    return TranscriptionResult(
        media=MediaInfo(path="/tmp/test.mp4", duration_sec=n_segments * 10.0),
        params=TranscriptionParams(model="small", device="cpu", compute_type="int8"),
        segments=segments,
    )


# ── Prompts ───────────────────────────────────────────────────────────────────

def test_build_chunk_prompt_contains_text() -> None:
    chunk = _make_chunk(0)
    prompt = build_chunk_prompt(chunk, 1, 5)
    assert chunk.text in prompt
    assert "1 de 5" in prompt
    assert "português" in prompt.lower()


def test_build_chunk_prompt_includes_duration() -> None:
    chunk = _make_chunk(0)
    prompt = build_chunk_prompt(chunk, 1, 1)
    # Duração do chunk: 30s → "30s" ou "0m30s"
    assert "30s" in prompt or "0m30s" in prompt


def test_build_merge_prompt_contains_all_summaries() -> None:
    summaries = ["resumo A", "resumo B", "resumo C"]
    prompt = build_merge_prompt(summaries)
    for s in summaries:
        assert s in prompt
    assert "3" in prompt  # quantidade de resumos
    assert "português" in prompt.lower()


def test_build_merge_prompt_empty_raises() -> None:
    with pytest.raises(ValueError):
        build_merge_prompt([])


def test_build_final_prompt_has_structure() -> None:
    prompt = build_final_prompt(["conteúdo consolidado"])
    assert "Visão Geral" in prompt
    assert "Principais Pontos" in prompt
    assert "Conclusões" in prompt


def test_build_final_prompt_includes_duration() -> None:
    prompt = build_final_prompt(["conteúdo"], total_duration_sec=125.0)
    assert "2m05s" in prompt


def test_build_final_prompt_empty_raises() -> None:
    with pytest.raises(ValueError):
        build_final_prompt([])


# ── SemanticJobQueue ──────────────────────────────────────────────────────────

def test_semantic_job_queue_submit_and_pop() -> None:
    q = SemanticJobQueue()
    chunks = [_make_chunk(0)]
    job = q.submit("sess-1", "batch", chunks)
    assert job.session_id == "sess-1"
    assert job.source_type == "batch"

    popped = q.pop(timeout=0.1)
    assert popped is not None
    assert popped.id == job.id


def test_semantic_job_queue_pop_empty_returns_none() -> None:
    q = SemanticJobQueue()
    result = q.pop(timeout=0.05)
    assert result is None


def test_semantic_job_cancel() -> None:
    q = SemanticJobQueue()
    job = q.submit("sess-2", "batch", [_make_chunk(0)])
    assert not job.is_cancelled()
    q.cancel("sess-2")
    assert job.is_cancelled()


def test_semantic_job_queue_closed_raises() -> None:
    q = SemanticJobQueue()
    q.close()
    with pytest.raises(RuntimeError, match="fechada"):
        q.submit("sess-3", "batch", [])


# ── SummarizationPipeline ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pipeline_single_chunk_returns_result() -> None:
    llm = _make_llm("resumo do trecho")
    # LLM chamado 2x: 1 chunk + 1 final (merge é pulado com 1 summary)
    # Mas o merge não é chamado se len(summaries) == 1 na tree_reduce
    pipeline = SummarizationPipeline(llm, model_name="test-model")
    job = SemanticJob(id="j1", session_id="sess", source_type="batch", chunks=[_make_chunk(0)])

    result = await pipeline.run(job)

    assert result.session_id == "sess"
    assert result.source_type == "batch"
    assert result.model_used == "test-model"
    assert len(result.chunk_summaries) == 1
    assert result.chunk_summaries[0].chunk_id == "chunk_sess_000"
    assert result.final_summary == "resumo do trecho"  # final usa o merge result passado pelo tree_reduce


@pytest.mark.asyncio
async def test_pipeline_multiple_chunks_all_summarized() -> None:
    responses = [f"resumo {i}" for i in range(5)]
    call_count = 0

    async def _chat(prompt: str) -> str:
        nonlocal call_count
        call_count += 1
        return responses[min(call_count - 1, len(responses) - 1)]

    llm = MagicMock()
    llm.chat = _chat

    chunks = [_make_chunk(i) for i in range(4)]
    pipeline = SummarizationPipeline(llm, model_name="m")
    job = SemanticJob(id="j2", session_id="sess", source_type="batch", chunks=chunks)

    result = await pipeline.run(job)

    assert len(result.chunk_summaries) == 4
    # Total de chamadas: 4 chunks + 1 merge (4 > 1) + 1 final
    assert call_count == 6


@pytest.mark.asyncio
async def test_pipeline_respects_max_concurrent() -> None:
    """Com max_concurrent=1, o semáforo serializa as chamadas."""
    concurrent_now = 0
    max_seen = 0

    async def _slow_chat(prompt: str) -> str:
        nonlocal concurrent_now, max_seen
        concurrent_now += 1
        max_seen = max(max_seen, concurrent_now)
        await asyncio.sleep(0.01)
        concurrent_now -= 1
        return "ok"

    llm = MagicMock()
    llm.chat = _slow_chat

    chunks = [_make_chunk(i) for i in range(4)]
    pipeline = SummarizationPipeline(llm, max_concurrent=1)
    job = SemanticJob(id="j3", session_id="sess", source_type="batch", chunks=chunks)
    await pipeline.run(job)

    assert max_seen == 1  # nunca mais de 1 chamada simultânea


@pytest.mark.asyncio
async def test_pipeline_cancelled_before_merge_raises() -> None:
    """Cancela após chunk summaries — deve levantar CancelledError."""
    chunks_done = 0

    async def _chat(prompt: str) -> str:
        nonlocal chunks_done
        chunks_done += 1
        return "ok"

    llm = MagicMock()
    llm.chat = _chat

    chunks = [_make_chunk(i) for i in range(2)]
    pipeline = SummarizationPipeline(llm)
    job = SemanticJob(id="j4", session_id="sess", source_type="batch", chunks=chunks)

    # Cancela antes de chamar run
    job.cancel()

    with pytest.raises(asyncio.CancelledError):
        await pipeline.run(job)


@pytest.mark.asyncio
async def test_pipeline_emits_progress_events() -> None:
    events: list[InsightProgressEvent] = []
    llm = _make_llm("ok")

    pipeline = SummarizationPipeline(
        llm,
        on_progress=events.append,
    )
    chunks = [_make_chunk(0), _make_chunk(1)]
    job = SemanticJob(id="j5", session_id="sess", source_type="realtime", chunks=chunks)
    await pipeline.run(job)

    assert len(events) > 0
    stages = [e.stage for e in events]
    assert "summarizing_chunks" in stages
    assert "done" in stages
    # progresso final deve ser 1.0
    assert events[-1].progress == 1.0
    # todos os eventos têm o session_id correto
    assert all(e.session_id == "sess" for e in events)
    assert all(e.source_type == "realtime" for e in events)


@pytest.mark.asyncio
async def test_pipeline_merge_batching_many_chunks() -> None:
    """Com 10 chunks, verifica que o pipeline converge para 1 summary final."""
    call_log: list[str] = []

    async def _chat(prompt: str) -> str:
        call_log.append("chat")
        return "resumo"

    llm = MagicMock()
    llm.chat = _chat

    chunks = [_make_chunk(i) for i in range(10)]
    pipeline = SummarizationPipeline(llm, max_concurrent=4)
    job = SemanticJob(id="j6", session_id="sess", source_type="batch", chunks=chunks)
    result = await pipeline.run(job)

    # 10 chunk calls + ceil(10/6)=2 merge calls (batches: [0..5],[6..9]) + 1 final
    assert result.final_summary == "resumo"
    # Verifica que houve mais de 10 chamadas (merge + final adicionais)
    assert len(call_log) > 10


# ── OllamaSummarizer ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ollama_summarizer_empty_result_returns_placeholder() -> None:
    llm = _make_llm()
    summarizer = OllamaSummarizer(llm)
    result = _make_result(0)  # sem segmentos
    text = await summarizer.summarize(result, "sess-empty")
    assert "sem" in text.lower()
    llm.chat.assert_not_called()


@pytest.mark.asyncio
async def test_ollama_summarizer_returns_final_summary() -> None:
    llm = _make_llm("resumo final da sessão")
    summarizer = OllamaSummarizer(
        llm,
        target_tokens=100,   # chunks pequenos para forçar múltiplos
        max_tokens=200,
        overlap_tokens=25,
    )
    result = _make_result(3)
    text = await summarizer.summarize(result, "sess-ok", source_type="batch")
    assert isinstance(text, str)
    assert len(text) > 0


# ── NoopSummarizer ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_noop_summarizer_returns_stub_text() -> None:
    summarizer = NoopSummarizer()
    result = _make_result(4)
    text = await summarizer.summarize(result, "sess-noop")
    assert "stub" in text
    assert "4" in text
