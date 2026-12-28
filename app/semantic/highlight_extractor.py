"""Extração de highlights (momentos importantes) a partir dos chunks de uma sessão."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal

from app.chunking.chunker import SemanticChunk
from app.core.logging import get_logger
from app.llm.base import LLMProvider
from app.semantic._json_parser import parse_json_array

log = get_logger(__name__)

_MIN_IMPORTANCE = 0.65
_MAX_PER_CHUNK = 3
_CONTENT_MAX_LEN = 500


@dataclass
class Highlight:
    """Momento de alta relevância em uma sessão com timestamp do chunk de origem."""

    content: str
    start_seconds: float
    end_seconds: float
    importance: float  # 0.0 a 1.0


def _build_highlight_prompt(chunk: SemanticChunk) -> str:
    start_m, start_s = divmod(int(chunk.start_seconds), 60)
    end_m, end_s = divmod(int(chunk.end_seconds), 60)
    time_range = f"{start_m}:{start_s:02d}–{end_m}:{end_s:02d}"

    return (
        f"Você é especialista em identificar momentos de alta relevância em transcrições ({time_range}).\n\n"
        "Trecho:\n"
        "---\n"
        f"{chunk.text.strip()}\n"
        "---\n\n"
        "Identifique apenas momentos que atendam a pelo menos UM critério:\n"
        "✓ Definição precisa de conceito ou termo técnico\n"
        "✓ Número, dado, estatística ou fato verificável\n"
        "✓ Decisão anunciada, compromisso assumido ou ação definida\n"
        "✓ Afirmação que contraria expectativa comum (insight real)\n"
        "✓ Alerta ou risco explicitamente mencionado\n\n"
        "NÃO inclua: contexto introdutório, repetições, transições, opiniões vagas.\n\n"
        "Calibração de importance:\n"
        "1.0 = decisão crítica ou dado numérico preciso\n"
        "0.8 = definição técnica clara ou alerta relevante\n"
        f"0.65 = insight ou observação notável (mínimo aceito: {_MIN_IMPORTANCE})\n\n"
        "Responda SOMENTE com JSON:\n"
        "[\n"
        '  {"content": "<descrição objetiva, máx 180 chars>", "importance": <0.65–1.0>}\n'
        "]\n\n"
        f"Retorne [] se nenhum momento atender os critérios. Máximo {_MAX_PER_CHUNK} itens."
    )


def _parse_highlights(response: str, chunk: SemanticChunk) -> list[Highlight]:
    items = parse_json_array(response, caller="HighlightExtractor")
    highlights: list[Highlight] = []
    for item in items:
        raw_content = str(item.get("content", "")).strip()
        if not raw_content:
            continue
        content = raw_content[:_CONTENT_MAX_LEN]
        try:
            importance = float(item.get("importance", 0.5))
        except (TypeError, ValueError):
            importance = 0.5
        importance = max(0.0, min(1.0, importance))
        if importance < _MIN_IMPORTANCE:
            continue
        highlights.append(
            Highlight(
                content=content,
                start_seconds=chunk.start_seconds,
                # O banco exige um intervalo positivo.
                end_seconds=max(chunk.end_seconds, chunk.start_seconds + 0.001),
                importance=importance,
            )
        )

    return sorted(highlights, key=lambda h: h.importance, reverse=True)[:_MAX_PER_CHUNK]


class HighlightExtractor:
    """Extrai highlights de uma sessão processando cada SemanticChunk com o LLM.

    Os timestamps de cada highlight correspondem ao intervalo do chunk de origem
    (não sub-timestamps, pois o LLM não tem acesso aos timestamps internos).

    Parâmetros
    ----------
    llm:
        Provider de linguagem.
    max_concurrent:
        Máximo de chunks processados simultaneamente.
    """

    def __init__(self, llm: LLMProvider, *, max_concurrent: int = 2) -> None:
        self._llm = llm
        self._sem = asyncio.Semaphore(max_concurrent)

    async def extract(
        self,
        session_id: str,
        chunks: list[SemanticChunk],
        source_type: Literal["batch", "realtime"] = "batch",
    ) -> list[Highlight]:
        """Extrai highlights de todos os chunks. Retorna lista ordenada por importância."""
        if not chunks:
            return []

        log.debug("highlights.extract.start", session_id=session_id, chunks=len(chunks))
        results = await asyncio.gather(*[self._extract_chunk(c) for c in chunks])
        all_highlights = [h for chunk_hl in results for h in chunk_hl]
        sorted_hl = sorted(all_highlights, key=lambda h: h.importance, reverse=True)
        log.info("highlights.extract.done", session_id=session_id, count=len(sorted_hl))
        return sorted_hl

    async def _extract_chunk(self, chunk: SemanticChunk) -> list[Highlight]:
        async with self._sem:
            response = await self._llm.chat(_build_highlight_prompt(chunk))
        return _parse_highlights(response, chunk)
