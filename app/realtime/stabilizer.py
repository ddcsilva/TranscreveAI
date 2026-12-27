"""Estabilizador de transcricoes parciais/finais.

Recebe eventos de providers (partial/final) e emite `SegmentEvent` para a UI evitando
duplicacao. Cada `index` no provider mapeia para um `index` global crescente,
permitindo que o mesmo segmento seja revisado in-place via `revision`.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

from app.core.events import SegmentEvent
from app.providers.base import TranscriptEvent

SegmentCb = Callable[[SegmentEvent], None]


@dataclass(slots=True)
class _LiveSegment:
    global_index: int
    revision: int
    start: float
    end: float
    text: str
    finalized: bool = False


class TranscriptStabilizer:
    """Mapeia eventos partial/final do provider para SegmentEvent estaveis.

    Garante:
    - mesmo `provider_index` reusa `global_index` e incrementa `revision`;
    - eventos finais nao sao re-emitidos como partial;
    - textos identicos consecutivos sao suprimidos;
    - finals consolidam o segmento e impedem revisao futura.
    """

    def __init__(self, job_id: str, on_segment: SegmentCb) -> None:
        self._job_id = job_id
        self._on_segment = on_segment
        self._by_provider_idx: dict[int, _LiveSegment] = {}
        self._next_global = 0
        self._lock = threading.Lock()

    def handle(self, event: TranscriptEvent) -> None:
        text = event.text.strip()
        if not text:
            return
        with self._lock:
            live = self._by_provider_idx.get(event.index)
            if live is None:
                live = _LiveSegment(
                    global_index=self._next_global,
                    revision=0,
                    start=event.start,
                    end=event.end,
                    text=text,
                )
                self._by_provider_idx[event.index] = live
                self._next_global += 1
            else:
                if live.finalized:
                    return
                if live.text == text and not event.is_final:
                    return
                live.revision += 1
                live.text = text
                live.start = event.start
                live.end = event.end
            if event.is_final:
                live.finalized = True
            self._on_segment(
                SegmentEvent(
                    job_id=self._job_id,
                    index=live.global_index,
                    start=live.start,
                    end=live.end,
                    text=live.text,
                    speaker=event.speaker,
                    is_partial=not event.is_final,
                    provider=event.provider,
                    is_final=event.is_final,
                    revision=live.revision,
                    confidence=event.confidence,
                )
            )

    def reset(self) -> None:
        with self._lock:
            self._by_provider_idx.clear()
            self._next_global = 0
