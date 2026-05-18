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
        "Você é analista sênior especializado em resumos executivos de conteúdo em português brasileiro.\n\n"
        f"Conteúdo consolidado{duration_context}:\n\n"
        f"{content}\n\n"
        "Produza um resumo executivo estruturado. "
        "A PRIMEIRA LINHA do output deve ser exatamente '## Visão Geral' — "
        "nenhuma frase antes disso. NÃO comece com 'Aqui está', 'Com base no texto', "
        "'O conteúdo apresenta' ou qualquer variação.\n\n"
        "## Visão Geral\n"
        "2–3 frases. Mencione o tema central com termos concretos extraídos do conteúdo.\n\n"
        "## Principais Pontos\n"
        "Lista de 4–8 itens. Cada item deve conter pelo menos um detalhe rastreável ao conteúdo "
        "(nome, número, conceito técnico, processo ou decisão real). "
        "Proibido: itens genéricos sem referência concreta.\n\n"
        "## Conclusões\n"
        "Decisões tomadas, compromissos assumidos ou próximos passos. "
        "OMITA esta seção inteira se o conteúdo não contiver nenhum desses elementos.\n\n"
        "Regra de ouro: toda frase deve agregar informação rastreável ao conteúdo original."
    )
