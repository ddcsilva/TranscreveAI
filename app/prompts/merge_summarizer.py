"""Template de prompt para mesclar múltiplos resumos parciais em um intermediário."""
from __future__ import annotations


def build_merge_prompt(summaries: list[str]) -> str:
    """Gera o prompt para mesclar uma lista de resumos parciais.

    Parâmetros
    ----------
    summaries:
        Lista de resumos de chunks consecutivos a serem mesclados.
        Deve conter pelo menos 2 elementos.
    """
    if not summaries:
        raise ValueError("summaries não pode ser vazia")

    numbered = "\n\n".join(
        f"**Resumo {i + 1}:**\n{s.strip()}" for i, s in enumerate(summaries)
    )

    return (
        "Você é um assistente especializado em síntese de conteúdo.\n\n"
        f"Abaixo estão {len(summaries)} resumos parciais de trechos consecutivos "
        "de uma mesma transcrição de áudio:\n\n"
        f"{numbered}\n\n"
        "Integre esses resumos em um único texto coeso em português. Você deve:\n"
        "- Eliminar redundâncias e repetições\n"
        "- Preservar todos os pontos importantes de cada resumo\n"
        "- Manter a ordem cronológica das informações\n"
        "- Usar linguagem fluida e natural\n\n"
        "Retorne apenas o texto integrado, sem títulos, prefixos ou metacomentários."
    )
