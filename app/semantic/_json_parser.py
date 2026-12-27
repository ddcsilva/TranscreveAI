"""Parser robusto de arrays JSON produzidos por LLMs.

Aceita respostas com texto extra, blocos de código markdown ou JSON puro.
"""

from __future__ import annotations

import json
import re

from app.core.logging import get_logger

log = get_logger(__name__)


def parse_json_array(text: str, *, caller: str = "") -> list[dict]:
    """Extrai um array JSON de uma resposta LLM com 3 estratégias de fallback.

    Estratégias (em ordem):
    1. Parsear o texto completo como JSON diretamente.
    2. Extrair bloco de código markdown (\\`\\`\\`json ... \\`\\`\\` ou \\`\\`\\` ... \\`\\`\\`).
    3. Encontrar o primeiro ``[ ... ]`` no texto com regex.

    Retorna lista vazia se nenhuma estratégia funcionar, sem levantar exceção.
    """
    text = text.strip()

    result = _try_parse(text)
    if result is not None:
        return result

    md_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if md_match:
        result = _try_parse(md_match.group(1).strip())
        if result is not None:
            return result

    # Greedy: captura o maior colchete possível
    arr_match = re.search(r"\[[\s\S]*\]", text)
    if arr_match:
        result = _try_parse(arr_match.group(0))
        if result is not None:
            return result

    log.warning("json_parse.failed", caller=caller, preview=text[:120])
    return []


def _try_parse(text: str) -> list[dict] | None:
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except (json.JSONDecodeError, ValueError):
        pass
    return None
