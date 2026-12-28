"""Semantic Chunker: divide TranscriptionResult em SemanticChunks com timestamps."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import groupby

from app.transcription.schemas import Segment, TranscriptionResult


@dataclass
class SemanticChunk:
    """Trecho semântico de uma sessão com timestamps e metadados de tokens.

    Campos
    ------
    chunk_id:
        Identificador único no formato ``chunk_{session_id}_{index:03d}``.
    session_id:
        ID da sessão (batch job_id ou realtime session_id) a que pertence.
    start_seconds:
        Timestamp do início do primeiro segmento incluído.
    end_seconds:
        Timestamp do fim do último segmento incluído.
    text:
        Texto concatenado de todos os segmentos do chunk.
    token_count:
        Estimativa de tokens (~4 chars/token).
    segment_indices:
        Índices dos segmentos originais (``Segment.index``) incluídos.
    """

    chunk_id: str
    session_id: str
    start_seconds: float
    end_seconds: float
    text: str
    token_count: int
    segment_indices: list[int] = field(default_factory=list)


def _estimate_tokens(text: str) -> int:
    """Estimativa simples: ~4 caracteres por token. Mínimo 1."""
    return max(1, len(text) // 4)


def _with_speakers(segments: list[Segment]) -> str:
    """Nomeia cada troca de voz para que o resumo saiba quem disse o quê."""
    lines: list[str] = []
    for speaker, group in groupby(segments, key=lambda s: s.speaker):
        text = " ".join(s.text.strip() for s in group)
        lines.append(f"{speaker}: {text}" if speaker else text)
    return "\n".join(lines)


class SemanticChunker:
    """Divide uma transcrição em chunks semânticos preservando fronteiras de segmentos.

    Garantias
    ---------
    - Nunca quebra no meio de um segmento (respeita ``Segment`` como unidade mínima).
    - Todo segmento aparece em ao menos um chunk (sem perda de conteúdo).
    - Chunks consecutivos compartilham segmentos de sobreposição (overlap).
    - Progresso garantido: cada iteração avança no mínimo 1 segmento.

    Parâmetros
    ----------
    target_tokens:
        Tamanho alvo de cada chunk em tokens (para quando parar de adicionar segmentos).
    max_tokens:
        Tamanho máximo absoluto — um único segmento pode exceder se necessário.
    overlap_tokens:
        Quantos tokens do fim do chunk anterior reaparecem no início do próximo.
    """

    def __init__(
        self,
        target_tokens: int = 1500,
        max_tokens: int = 2000,
        overlap_tokens: int = 150,
    ) -> None:
        if target_tokens >= max_tokens:
            raise ValueError(
                f"target_tokens ({target_tokens}) deve ser < max_tokens ({max_tokens})"
            )
        if overlap_tokens >= target_tokens:
            raise ValueError(
                f"overlap_tokens ({overlap_tokens}) deve ser < target_tokens ({target_tokens})"
            )
        self._target = target_tokens
        self._max = max_tokens
        self._overlap = overlap_tokens

    def chunk(self, result: TranscriptionResult, session_id: str) -> list[SemanticChunk]:
        """Divide ``result.segments`` em ``SemanticChunk``s.

        Parâmetros
        ----------
        result:
            Resultado de transcrição com segmentos e timestamps.
        session_id:
            ID da sessão usado no ``chunk_id`` e nos metadados.

        Retorna
        -------
        list[SemanticChunk]
            Lista ordenada de chunks. Vazia se não há segmentos com texto.
        """
        segments = [s for s in result.segments if s.text.strip()]
        if not segments:
            return []

        seg_tokens = [_estimate_tokens(s.text) for s in segments]
        chunks: list[SemanticChunk] = []
        i = 0  # índice do primeiro segmento do chunk atual
        chunk_idx = 0

        while i < len(segments):
            current_tokens = 0
            j = i  # índice exclusivo do fim do chunk (próximo a adicionar)

            # Acumula segmentos até atingir target ou max
            while j < len(segments):
                t = seg_tokens[j]
                # Respeita max, mas garante pelo menos 1 segmento por chunk
                if current_tokens + t > self._max and j > i:
                    break
                current_tokens += t
                j += 1
                if current_tokens >= self._target:
                    break

            # Constrói o chunk com segmentos [i, j)
            chunk_segs = segments[i:j]
            text = _with_speakers(chunk_segs)
            chunks.append(
                SemanticChunk(
                    chunk_id=f"chunk_{session_id}_{chunk_idx:03d}",
                    session_id=session_id,
                    start_seconds=chunk_segs[0].start,
                    end_seconds=chunk_segs[-1].end,
                    text=text,
                    token_count=current_tokens,
                    segment_indices=[s.index for s in chunk_segs],
                )
            )
            chunk_idx += 1

            if j >= len(segments):
                break

            # Calcula o overlap: retrocede do fim do chunk até acumular overlap_tokens
            overlap_acc = 0
            next_i = j  # ponto de início do próximo chunk sem overlap
            for k in range(j - 1, i - 1, -1):
                overlap_acc += seg_tokens[k]
                if overlap_acc >= self._overlap:
                    next_i = k
                    break

            # Garante progresso: next_i deve ser > i
            i = max(next_i, i + 1)

        return chunks
