"""Template de prompt para o resumo executivo final estruturado."""
from __future__ import annotations


def build_final_prompt(
    summaries: list[str],
    *,
    total_duration_sec: float | None = None,
) -> str:
    """Gera o prompt para produzir o resumo executivo final e estruturado.

    Parâmetros
    ----------
    summaries:
        Resumos consolidados (resultado da fase de merge). Geralmente 1 elemento
        após a redução em árvore, mas aceita múltiplos para sessões grandes.
    total_duration_sec:
        Duração total da transcrição em segundos (opcional — enriquece contexto).
    """
    if not summaries:
        raise ValueError("summaries não pode ser vazia")

    duration_context = ""
    if total_duration_sec is not None and total_duration_sec > 0:
        minutes = int(total_duration_sec) // 60
        seconds = int(total_duration_sec) % 60
        duration_context = (
            f" de uma transcrição de áudio com duração total de "
            f"{minutes}m{seconds:02d}s"
        )

    content = "\n\n".join(s.strip() for s in summaries)

    return (
        "Você é um assistente especializado em síntese de conteúdo.\n\n"
        f"A seguir está o conteúdo consolidado{duration_context}:\n\n"
        f"{content}\n\n"
        "Com base nesse conteúdo, crie um **resumo executivo** em português "
        "com a seguinte estrutura:\n\n"
        "## Visão Geral\n"
        "(2–3 frases descrevendo o tema e contexto geral)\n\n"
        "## Principais Pontos\n"
        "(lista de 3–7 tópicos-chave discutidos)\n\n"
        "## Conclusões\n"
        "(decisões, compromissos ou próximos passos — omita se não houver)\n\n"
        "Use markdown para formatação. Seja direto e informativo."
    )
