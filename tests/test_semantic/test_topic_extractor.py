"""Testes para TopicExtractor e o parser JSON subjacente."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.semantic._json_parser import parse_json_array
from app.semantic.topic_extractor import TopicExtractor

# ── parse_json_array ──────────────────────────────────────────────────────────


def test_parse_json_array_direct() -> None:
    data = [{"topic": "foo", "relevance": 0.9}]
    assert parse_json_array(json.dumps(data)) == data


def test_parse_json_array_markdown_block() -> None:
    text = '```json\n[{"topic": "bar", "relevance": 0.7}]\n```'
    result = parse_json_array(text)
    assert len(result) == 1
    assert result[0]["topic"] == "bar"


def test_parse_json_array_markdown_no_lang() -> None:
    text = '```\n[{"topic": "baz", "relevance": 0.5}]\n```'
    result = parse_json_array(text)
    assert result[0]["topic"] == "baz"


def test_parse_json_array_embedded_in_prose() -> None:
    text = 'Aqui estão os tópicos: [{"topic": "A", "relevance": 0.8}] Espero que ajude.'
    result = parse_json_array(text)
    assert len(result) == 1
    assert result[0]["topic"] == "A"


def test_parse_json_array_malformed_returns_empty() -> None:
    assert parse_json_array("Isso não é JSON") == []
    assert parse_json_array("") == []
    assert parse_json_array("{broken}") == []


def test_parse_json_array_filters_non_dicts() -> None:
    text = '[{"topic": "ok"}, "string_item", 42, {"relevance": 0.5}]'
    result = parse_json_array(text)
    # filtra itens que não são dicts
    assert all(isinstance(r, dict) for r in result)


# ── TopicExtractor ────────────────────────────────────────────────────────────


def _make_llm(response: str) -> MagicMock:
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=response)
    return llm


@pytest.mark.asyncio
async def test_extract_topics_from_valid_json() -> None:
    raw = json.dumps(
        [
            {"topic": "Infraestrutura AWS", "relevance": 0.95},
            {"topic": "Custos de cloud", "relevance": 0.80},
        ]
    )
    llm = _make_llm(raw)
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-1", "Resumo sobre AWS e custos.")

    assert len(topics) == 2
    assert topics[0].topic == "Infraestrutura AWS"
    assert topics[0].relevance == pytest.approx(0.95)
    assert topics[1].relevance == pytest.approx(0.80)


@pytest.mark.asyncio
async def test_extract_topics_from_markdown_json() -> None:
    raw = '```json\n[{"topic": "DevOps", "relevance": 0.9}]\n```'
    llm = _make_llm(raw)
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-2", "Discussão sobre DevOps.")
    assert len(topics) == 1
    assert topics[0].topic == "DevOps"


@pytest.mark.asyncio
async def test_extract_topics_malformed_returns_empty() -> None:
    llm = _make_llm("Não consegui processar o resumo.")
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-3", "Algum resumo.")
    assert topics == []


@pytest.mark.asyncio
async def test_extract_topics_clamps_relevance() -> None:
    raw = json.dumps(
        [
            {"topic": "Tópico A", "relevance": 1.5},  # acima do limite
            {"topic": "Tópico B", "relevance": -0.2},  # abaixo do limite
        ]
    )
    llm = _make_llm(raw)
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-4", "Resumo.")

    assert all(0.0 <= t.relevance <= 1.0 for t in topics)


@pytest.mark.asyncio
async def test_extract_topics_sorted_by_relevance_desc() -> None:
    raw = json.dumps(
        [
            {"topic": "Menor", "relevance": 0.3},
            {"topic": "Maior", "relevance": 0.9},
            {"topic": "Médio", "relevance": 0.6},
        ]
    )
    llm = _make_llm(raw)
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-5", "Resumo.")

    relevances = [t.relevance for t in topics]
    assert relevances == sorted(relevances, reverse=True)


@pytest.mark.asyncio
async def test_extract_topics_max_10() -> None:
    raw = json.dumps(
        [{"topic": f"Tópico {i}", "relevance": round(1.0 - i * 0.05, 2)} for i in range(15)]
    )
    llm = _make_llm(raw)
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-6", "Resumo com muitos tópicos.")
    assert len(topics) <= 10


@pytest.mark.asyncio
async def test_extract_topics_empty_summary_returns_empty() -> None:
    llm = _make_llm("[]")
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-7", "   ")
    assert topics == []
    llm.chat.assert_not_called()


@pytest.mark.asyncio
async def test_extract_topics_truncates_long_topic_name() -> None:
    long_topic = "X" * 300
    raw = json.dumps([{"topic": long_topic, "relevance": 0.8}])
    llm = _make_llm(raw)
    extractor = TopicExtractor(llm)
    topics = await extractor.extract("sess-8", "Resumo.")
    assert len(topics[0].topic) <= 200
