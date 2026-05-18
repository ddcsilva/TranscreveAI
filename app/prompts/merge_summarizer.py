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
        f"[Parte {i + 1}]\n{s.strip()}" for i, s in enumerate(summaries)
    )

    return (
        "Você é analista de conteúdo especializado em consolidação de resumos em português brasileiro.\n\n"
        f"{len(summaries)} partes consecutivas da mesma transcrição:\n\n"
        f"{numbered}\n\n"
        "Consolide em um único texto coeso. Regras:\n"
        "- Preserve TODOS os fatos específicos: nomes, números, termos e decisões\n"
        "- Elimine apenas repetições literais da mesma informação\n"
        "- Mantenha encadeamentos causais (o quê + por quê)\n"
        "- Ordem cronológica, linguagem fluida, sem subtítulos ou marcadores\n\n"
        "Retorne apenas o texto consolidado, sem prefixo, título ou metacomentário."
    )
