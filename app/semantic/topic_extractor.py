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
        "Você é analista temático especializado em identificar assuntos concretos de transcrições em português brasileiro.\n\n"
        "Resumo:\n"
        "---\n"
        f"{summary.strip()}\n"
        "---\n\n"
        "Extraia os tópicos CONCRETOS presentes. Responda SOMENTE com JSON:\n"
        "[\n"
        '  {"topic": "<nome específico do tópico>", "relevance": <0.0–1.0>}\n'
        "]\n\n"
        "Critérios:\n"
        '- "topic": nome de conceito técnico, processo, decisão, produto, pessoa ou dado real — máx 100 chars\n'
        '- Calibração de "relevance": 0.9–1.0 = tema central recorrente; '
        "0.7–0.89 = tema secundário relevante; abaixo de 0.7 = mencionado mas não central\n"
        f"- Entre 3 e {_MAX_TOPICS} tópicos, ordem decrescente de relevância\n"
        '- PROIBIDO: "Introdução", "Contexto", "Visão Geral", "Apresentação", '
        '"Outros", "Considerações Finais" ou qualquer título genérico\n'
        "- Retorne apenas o array JSON, sem texto antes ou depois"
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
