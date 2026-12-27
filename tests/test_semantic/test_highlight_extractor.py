"""Testes para HighlightExtractor."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.chunking.chunker import SemanticChunk
from app.semantic.highlight_extractor import HighlightExtractor

# ── Helpers ───────────────────────────────────────────────────────────────────


def _make_chunk(idx: int, start: float = 0.0, end: float = 30.0) -> SemanticChunk:
    return SemanticChunk(
        chunk_id=f"chunk_sess_{idx:03d}",
        session_id="sess",
        start_seconds=start,
        end_seconds=end,
        text=f"Conteúdo importante do trecho {idx}. " * 30,
        token_count=200,
        segment_indices=[idx],
    )


def _make_llm(response: str) -> MagicMock:
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=response)
    return llm


# ── Testes ────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_extract_highlights_from_valid_json() -> None:
    raw = json.dumps(
        [
            {"content": "Decisão importante sobre arquitetura", "importance": 0.9},
            {"content": "Menção a prazo crítico", "importance": 0.75},
        ]
    )
    llm = _make_llm(raw)
    extractor = HighlightExtractor(llm)
    highlights = await extractor.extract("sess", [_make_chunk(0)])

    assert len(highlights) == 2
    assert highlights[0].content == "Decisão importante sobre arquitetura"
    assert highlights[0].importance == pytest.approx(0.9)


@pytest.mark.asyncio
async def test_extract_highlights_sets_chunk_timestamps() -> None:
    """Timestamps do highlight devem vir do chunk, não do LLM."""
    raw = json.dumps([{"content": "Destaque", "importance": 0.8}])
    llm = _make_llm(raw)
    extractor = HighlightExtractor(llm)
    chunk = _make_chunk(0, start=120.0, end=150.0)
    highlights = await extractor.extract("sess", [chunk])

    assert highlights[0].start_seconds == pytest.approx(120.0)
    assert highlights[0].end_seconds == pytest.approx(150.0)


@pytest.mark.asyncio
async def test_extract_highlights_filters_below_min_importance() -> None:
    raw = json.dumps(
        [
            {"content": "Importante", "importance": 0.9},
            {"content": "Irrelevante", "importance": 0.649},  # abaixo de 0.65
            {"content": "Limítrofe", "importance": 0.65},  # exatamente no limite
        ]
    )
    llm = _make_llm(raw)
    extractor = HighlightExtractor(llm)
    highlights = await extractor.extract("sess", [_make_chunk(0)])

    importances = [h.importance for h in highlights]
    assert importances == [0.9, 0.65]
    assert len(highlights) == 2  # "Irrelevante" filtrado


@pytest.mark.asyncio
async def test_extract_highlights_malformed_json_returns_empty() -> None:
    llm = _make_llm("Não encontrei nada relevante.")
    extractor = HighlightExtractor(llm)
    highlights = await extractor.extract("sess", [_make_chunk(0)])
    assert highlights == []


@pytest.mark.asyncio
async def test_extract_highlights_empty_chunks_returns_empty() -> None:
    llm = _make_llm("[]")
    extractor = HighlightExtractor(llm)
    highlights = await extractor.extract("sess", [])
    assert highlights == []
    llm.chat.assert_not_called()


@pytest.mark.asyncio
async def test_extract_highlights_multiple_chunks_combined() -> None:
    """Highlights de múltiplos chunks são combinados e ordenados."""
    responses = [
        json.dumps([{"content": f"Destaque chunk {i}", "importance": round(0.7 + i * 0.05, 2)}])
        for i in range(3)
    ]
    call_count = 0

    async def _chat(prompt: str) -> str:
        nonlocal call_count
        resp = responses[call_count % len(responses)]
        call_count += 1
        return resp

    llm = MagicMock()
    llm.chat = _chat
    chunks = [_make_chunk(i, start=i * 30.0, end=(i + 1) * 30.0) for i in range(3)]
    extractor = HighlightExtractor(llm, max_concurrent=2)
    highlights = await extractor.extract("sess", chunks)

    assert len(highlights) == 3
    # ordenados por importância decrescente
    importances = [h.importance for h in highlights]
    assert importances == sorted(importances, reverse=True)


@pytest.mark.asyncio
async def test_extract_highlights_max_per_chunk() -> None:
    """Máximo de 3 highlights por chunk."""
    raw = json.dumps(
        [{"content": f"Highlight {i}", "importance": round(0.9 - i * 0.05, 2)} for i in range(10)]
    )
    llm = _make_llm(raw)
    extractor = HighlightExtractor(llm)
    highlights = await extractor.extract("sess", [_make_chunk(0)])
    assert len(highlights) <= 3


@pytest.mark.asyncio
async def test_extract_highlights_clamps_importance() -> None:
    raw = json.dumps(
        [
            {"content": "Acima do limite", "importance": 1.5},
        ]
    )
    llm = _make_llm(raw)
    extractor = HighlightExtractor(llm)
    highlights = await extractor.extract("sess", [_make_chunk(0)])
    assert all(0.0 <= h.importance <= 1.0 for h in highlights)


@pytest.mark.asyncio
async def test_extract_highlights_from_markdown_json() -> None:
    raw = '```json\n[{"content": "Ponto crítico", "importance": 0.85}]\n```'
    llm = _make_llm(raw)
    extractor = HighlightExtractor(llm)
    highlights = await extractor.extract("sess", [_make_chunk(0)])
    assert len(highlights) == 1
    assert highlights[0].content == "Ponto crítico"
