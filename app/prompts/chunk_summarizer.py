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
        "Você é analista de conteúdo especializado em transcrições de áudio em português brasileiro.\n\n"
        f"Trecho {chunk_index} de {total_chunks} — duração: {duration_str}\n\n"
        "---\n"
        f"{chunk.text}\n"
        "---\n\n"
        "Resuma este trecho em português brasileiro (máx. 5 frases densas). Obrigatório:\n"
        "- Mencione nomes próprios, siglas, termos técnicos e números exatos quando presentes\n"
        "- Inclua decisões, conclusões e compromissos explicitamente mencionados\n"
        "- Preserve relações causais (o quê + por quê)\n\n"
        "PROIBIDO: introduções como 'Neste trecho…', 'O texto trata…'; "
        "frases sem nenhum detalhe concreto; informações não presentes no trecho."
    )
