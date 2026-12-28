"""Testes unitários para SemanticChunker e SemanticChunk."""

from __future__ import annotations

import pytest

from app.chunking.chunker import SemanticChunker, _estimate_tokens
from app.transcription.schemas import MediaInfo, Segment, TranscriptionParams, TranscriptionResult

# ── Helpers ──────────────────────────────────────────────────────────────────


def _make_result(texts: list[str], duration_per: float = 5.0) -> TranscriptionResult:
    """Cria um TranscriptionResult com segmentos artificiais."""
    segments = [
        Segment(
            index=i,
            start=i * duration_per,
            end=(i + 1) * duration_per,
            text=t,
        )
        for i, t in enumerate(texts)
    ]
    return TranscriptionResult(
        media=MediaInfo(path="/tmp/test.mp4", duration_sec=len(texts) * duration_per),
        params=TranscriptionParams(model="small", device="cpu", compute_type="int8"),
        segments=segments,
    )


SESSION_ID = "test-session-abc123"


# ── _estimate_tokens ──────────────────────────────────────────────────────────


def test_estimate_tokens_basic() -> None:
    assert _estimate_tokens("abcd") == 1  # 4 chars → 1 token
    assert _estimate_tokens("a" * 400) == 100  # 400 chars → 100 tokens
    assert _estimate_tokens("") == 1  # mínimo 1


# ── SemanticChunker — casos de borda ─────────────────────────────────────────


def test_empty_result_returns_no_chunks() -> None:
    chunker = SemanticChunker()
    result = _make_result([])
    assert chunker.chunk(result, SESSION_ID) == []


def test_blank_segments_ignored() -> None:
    chunker = SemanticChunker()
    result = _make_result(["   ", "", "  "])
    assert chunker.chunk(result, SESSION_ID) == []


def test_single_segment_one_chunk() -> None:
    chunker = SemanticChunker()
    result = _make_result(["Um único segmento."])
    chunks = chunker.chunk(result, SESSION_ID)
    assert len(chunks) == 1
    assert chunks[0].session_id == SESSION_ID
    assert chunks[0].start_seconds == 0.0
    assert chunks[0].segment_indices == [0]


# ── SemanticChunker — formato de chunk_id ────────────────────────────────────


def test_chunk_ids_are_sequential() -> None:
    texts = ["x " * 400] * 10  # ~200 tokens cada
    chunker = SemanticChunker(target_tokens=300, max_tokens=500, overlap_tokens=75)
    result = _make_result(texts)
    chunks = chunker.chunk(result, SESSION_ID)
    for i, chunk in enumerate(chunks):
        assert chunk.chunk_id == f"chunk_{SESSION_ID}_{i:03d}"


# ── SemanticChunker — nenhum segmento perdido ────────────────────────────────


def test_no_segment_lost() -> None:
    """Todo índice de segmento deve aparecer em pelo menos um chunk."""
    texts = ["palavra " * 50] * 20  # 20 segmentos, ~100 tokens cada
    chunker = SemanticChunker(target_tokens=300, max_tokens=500, overlap_tokens=75)
    result = _make_result(texts)
    chunks = chunker.chunk(result, SESSION_ID)

    covered: set[int] = set()
    for chunk in chunks:
        covered.update(chunk.segment_indices)

    all_indices = {s.index for s in result.segments}
    assert covered == all_indices


# ── SemanticChunker — nenhum chunk excede max_tokens ─────────────────────────


def test_no_chunk_exceeds_max_tokens() -> None:
    """token_count de cada chunk não deve ultrapassar max_tokens + 1 segmento de tolerância."""
    texts = ["palavra " * 100] * 30  # ~200 tokens cada
    max_t = 700
    chunker = SemanticChunker(target_tokens=500, max_tokens=max_t, overlap_tokens=100)
    result = _make_result(texts)
    chunks = chunker.chunk(result, SESSION_ID)

    # Tolerância de 1 segmento: chunker não quebra segmentos, então max pode ser
    # excedido em no máximo o tamanho do segmento que causou estouro.
    seg_max_tokens = max(_estimate_tokens(t) for t in texts)
    for chunk in chunks:
        assert chunk.token_count <= max_t + seg_max_tokens, (
            f"{chunk.chunk_id} com {chunk.token_count} tokens > {max_t + seg_max_tokens}"
        )


# ── SemanticChunker — overlap entre chunks consecutivos ──────────────────────


def test_overlap_between_consecutive_chunks() -> None:
    """Chunks consecutivos devem compartilhar pelo menos um segmento (overlap)."""
    texts = ["palavra " * 50] * 15  # ~100 tokens cada
    chunker = SemanticChunker(target_tokens=250, max_tokens=400, overlap_tokens=120)
    result = _make_result(texts)
    chunks = chunker.chunk(result, SESSION_ID)

    assert len(chunks) >= 2, "Precisa de pelo menos 2 chunks para testar overlap"
    for prev, curr in zip(chunks, chunks[1:], strict=False):
        prev_set = set(prev.segment_indices)
        curr_set = set(curr.segment_indices)
        assert prev_set & curr_set, f"Sem overlap entre {prev.chunk_id} e {curr.chunk_id}"


# ── SemanticChunker — timestamps ─────────────────────────────────────────────


def test_timestamps_match_segments() -> None:
    texts = ["abc " * 100] * 5
    duration = 3.0
    chunker = SemanticChunker(target_tokens=150, max_tokens=250, overlap_tokens=50)
    result = _make_result(texts, duration_per=duration)
    chunks = chunker.chunk(result, SESSION_ID)

    # Cria mapa index → Segment para lookup rápido
    seg_map = {s.index: s for s in result.segments}
    for chunk in chunks:
        first_idx = chunk.segment_indices[0]
        last_idx = chunk.segment_indices[-1]
        assert chunk.start_seconds == seg_map[first_idx].start
        assert chunk.end_seconds == seg_map[last_idx].end


# ── SemanticChunker — validação de parâmetros ────────────────────────────────


def test_invalid_params_target_gte_max_raises() -> None:
    with pytest.raises(ValueError, match="target_tokens"):
        SemanticChunker(target_tokens=500, max_tokens=500)  # igual: inválido

    with pytest.raises(ValueError, match="target_tokens"):
        SemanticChunker(target_tokens=600, max_tokens=500)  # maior: inválido


def test_invalid_params_overlap_gte_target_raises() -> None:
    with pytest.raises(ValueError, match="overlap_tokens"):
        SemanticChunker(target_tokens=200, max_tokens=400, overlap_tokens=200)

    with pytest.raises(ValueError, match="overlap_tokens"):
        SemanticChunker(target_tokens=200, max_tokens=400, overlap_tokens=300)


def test_chunk_text_says_who_spoke() -> None:
    from app.transcription.schemas import (
        MediaInfo,
        Segment,
        TranscriptionParams,
        TranscriptionResult,
    )

    texts = [("Ana", "Eu preparo."), ("Ana", "Até sexta."), ("Bruno", "Certo."), (None, "Fim.")]
    segments = [
        Segment(index=i, start=i, end=i + 1, text=t, speaker=s) for i, (s, t) in enumerate(texts)
    ]
    result = TranscriptionResult(
        media=MediaInfo(path="a"), params=TranscriptionParams(), segments=segments
    )
    assert SemanticChunker().chunk(result, "s")[0].text == (
        "Ana: Eu preparo. Até sexta.\nBruno: Certo.\nFim."
    )
