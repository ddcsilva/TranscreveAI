"""Extração de tópicos principais a partir do resumo final de uma sessão."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.logging import get_logger
from app.llm.base import LLMProvider
from app.semantic._json_parser import parse_json_array

log = get_logger(__name__)

_MAX_TOPICS = 10
_TOPIC_MAX_LEN = 200


@dataclass
class Topic:
    """Tópico extraído de uma sessão com grau de relevância."""

    topic: str
    relevance: float  # 0.0 a 1.0


def _build_topics_prompt(summary: str) -> str:
    return (
        "Analise o resumo abaixo e extraia os TÓPICOS CONCRETOS discutidos.\n\n"
        "Retorne APENAS um array JSON válido:\n"
        '[\n  {"topic": "Nome específico do tópico", "relevance": 0.95},\n  ...\n]\n\n'
        "Regras:\n"
        '- Cada "topic" deve mencionar algo ESPECÍFICO do conteúdo (nome de conceito, processo, decisão, pessoa ou dado)\n'
        '- Evite tópicos genéricos como "Introdução", "Contexto Geral", "Visão Geral", "Apresentação"\n'
        '- "relevance": 0.0 a 1.0 (1.0 = mais central para o conteúdo)\n'
        f"- Entre 3 e {_MAX_TOPICS} tópicos, ordenados por relevância decrescente\n"
        "- Nenhum texto antes ou depois do array JSON\n\n"
        "Resumo:\n"
        "---\n"
        f"{summary.strip()}\n"
        "---"
    )


def _parse_topics(response: str) -> list[Topic]:
    items = parse_json_array(response, caller="TopicExtractor")
    topics: list[Topic] = []
    for item in items:
        raw_topic = str(item.get("topic", "")).strip()
        if not raw_topic:
            continue
        topic = raw_topic[:_TOPIC_MAX_LEN]
        try:
            relevance = float(item.get("relevance", 0.5))
        except (TypeError, ValueError):
            relevance = 0.5
        relevance = max(0.0, min(1.0, relevance))
        topics.append(Topic(topic=topic, relevance=relevance))

    return sorted(topics, key=lambda t: t.relevance, reverse=True)[:_MAX_TOPICS]


class TopicExtractor:
    """Extrai tópicos de uma sessão a partir do seu resumo final.

    Usa o LLM para identificar os assuntos principais e retorna uma lista
    de ``Topic`` ordenada por relevância decrescente.
    """

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def extract(
        self,
        session_id: str,
        final_summary: str,
        source_type: Literal["batch", "realtime"] = "batch",
    ) -> list[Topic]:
        """Extrai tópicos do ``final_summary`` de uma sessão.

        Retorna lista vazia se o LLM retornar resposta inválida, sem levantar exceção.
        """
        if not final_summary.strip():
            return []

        log.debug("topics.extract.start", session_id=session_id)
        response = await self._llm.chat(_build_topics_prompt(final_summary))
        topics = _parse_topics(response)
        log.info("topics.extract.done", session_id=session_id, count=len(topics))
        return topics
