"""Templates de prompt para sumarização de chunks individuais."""
from __future__ import annotations

from app.chunking.chunker import SemanticChunk


def build_chunk_prompt(chunk: SemanticChunk, chunk_index: int, total_chunks: int) -> str:
    """Gera o prompt para sumarizar um único SemanticChunk.

    Parâmetros
    ----------
    chunk:
        O trecho a ser sumarizado.
    chunk_index:
        Posição 1-based do chunk na sessão (para contexto).
    total_chunks:
        Total de chunks da sessão (para contexto).
    """
    duration_sec = chunk.end_seconds - chunk.start_seconds
    minutes, seconds = divmod(int(duration_sec), 60)
    duration_str = f"{minutes}m{seconds:02d}s" if minutes else f"{seconds}s"

    return (
        "Você é um assistente especializado em sumarização de transcrições de áudio.\n\n"
        f"Abaixo está o trecho {chunk_index} de {total_chunks} de uma transcrição "
        f"(duração: {duration_str}, aproximadamente {chunk.token_count} tokens):\n\n"
        "---\n"
        f"{chunk.text}\n"
        "---\n\n"
        "Escreva um resumo conciso deste trecho em português. Preserve:\n"
        "- Os tópicos e assuntos principais discutidos\n"
        "- Conclusões, decisões ou compromissos mencionados\n"
        "- Nomes próprios, siglas e termos técnicos relevantes\n\n"
        "Seja objetivo. Não inclua saudações, introduções nem metacomentários sobre o texto."
    )
