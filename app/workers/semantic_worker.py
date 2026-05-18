"""Worker Qt para o pipeline semântico (sumarização + tópicos + highlights)."""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QObject, Signal, Slot

from app.core.events import InsightProgressEvent, InsightsReadyEvent
from app.core.logging import get_logger
from app.workers.async_runner import AsyncRunner

if TYPE_CHECKING:
    pass

log = get_logger(__name__)


class SemanticWorker(QObject):
    """Gerencia o pipeline semântico completo para uma sessão.

    Toda execução assíncrona corre num ``AsyncRunner`` (thread daemon separada).
    Signals são emitidos a partir dessa thread e entregues ao receiver Qt via
    QueuedConnection automático.

    Fluxo por chamada a ``generate_insights``:
      1. Carrega segmentos do DB (SessionService)
      2. Cria SemanticChunks
      3. SummarizationPipeline (hierárquico, paralelo até max_concurrent)
      4. TopicExtractor
      5. HighlightExtractor
      6. Persiste via AIRepository
      7. Emite ``insights_ready``

    Sinais
    ------
    insight_progress : InsightProgressEvent
    insights_ready   : InsightsReadyEvent
    insights_error   : (session_id: str, message: str)
    """

    insight_progress = Signal(object)   # InsightProgressEvent
    insights_ready = Signal(object)     # InsightsReadyEvent
    insights_error = Signal(str, str)   # (session_id, error_message)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._runner = AsyncRunner()
        self._runner.start()

    @Slot(str, str)
    def generate_insights(self, session_id: str, source_type: str) -> None:
        """Inicia o pipeline completo para *session_id*. Retorna imediatamente."""
        fut = self._runner.submit(self._run_pipeline(session_id, source_type))
        fut.add_done_callback(lambda f: self._on_done(session_id, f))

    def _on_done(self, session_id: str, fut: "asyncio.Future[None]") -> None:
        try:
            exc = fut.exception()
        except asyncio.CancelledError:
            return
        if exc is not None and not isinstance(exc, asyncio.CancelledError):
            msg = f"{type(exc).__name__}: {exc}"
            log.error("semantic_worker.failed", session_id=session_id, error=msg)
            self.insights_error.emit(session_id, msg)

    async def _run_pipeline(  # noqa: C901
        self, session_id: str, source_type: str
    ) -> None:
        from app.ai_pipeline.pipeline import SummarizationPipeline
        from app.ai_pipeline.semantic_queue import SemanticJob
        from app.chunking.chunker import SemanticChunker
        from app.core.config import get_settings
        from app.database.connection import get_connection
        from app.database.session_service import SessionService
        from app.llm.ollama_client import OllamaClient
        from app.repositories.ai_repository import AIRepository
        from app.semantic.highlight_extractor import HighlightExtractor
        from app.semantic.topic_extractor import TopicExtractor
        from app.transcription.schemas import (
            MediaInfo,
            Segment,
            TranscriptionParams,
            TranscriptionResult,
        )

        settings = get_settings()
        conn = get_connection()
        ai_repo = AIRepository(conn)
        stype: Literal["batch", "realtime"] = source_type  # type: ignore[assignment]

        def _progress(stage: str, pct: float, msg: str = "") -> None:
            self.insight_progress.emit(
                InsightProgressEvent(
                    session_id=session_id,
                    source_type=stype,
                    stage=stage,  # type: ignore[arg-type]
                    progress=pct,
                    message=msg,
                )
            )

        # 1 ── carrega segmentos ─────────────────────────────────────────────
        _progress("chunking", 0.05, "Carregando transcrição…")
        detail = SessionService().get_session_detail(source_type, session_id)
        if not detail.segments:
            _progress("done", 1.0, "Sem segmentos para processar.")
            return

        segments = [
            Segment(
                index=seg.idx,
                start=seg.start_sec,
                end=seg.end_sec,
                text=seg.text,
                speaker=seg.speaker,
            )
            for seg in detail.segments
        ]
        tr = TranscriptionResult(
            media=MediaInfo(
                path=detail.row.title,
                duration_sec=detail.row.duration_sec,
            ),
            params=TranscriptionParams(),
            segments=segments,
        )

        # 2 ── chunking ─────────────────────────────────────────────────────
        chunks = SemanticChunker().chunk(tr, session_id)
        _progress("chunking", 0.10, f"{len(chunks)} trechos criados.")

        # 3 ── LLM client ───────────────────────────────────────────────────
        llm = OllamaClient(
            base_url=str(settings.ollama_base_url),
            model=settings.ollama_model,
            timeout=settings.ollama_timeout_sec,
        )

        # 4 ── sumarização hierárquica ───────────────────────────────────────
        pipeline = SummarizationPipeline(
            llm,
            max_concurrent=settings.ollama_max_concurrent,
            model_name=settings.ollama_model,
            on_progress=lambda ev: self.insight_progress.emit(ev),
        )
        job = SemanticJob(
            id=f"{session_id[:8]}_ui",
            session_id=session_id,
            source_type=stype,
            chunks=chunks,
        )
        summ_result = await pipeline.run(job)
        ai_repo.save_summaries(summ_result)

        # 5 ── tópicos ───────────────────────────────────────────────────────
        _progress("extracting_topics", 0.80, "Extraindo tópicos…")
        topics = await TopicExtractor(llm).extract(
            session_id, summ_result.final_summary, source_type
        )
        ai_repo.save_topics(session_id, source_type, topics)

        # 6 ── highlights ────────────────────────────────────────────────────
        _progress("extracting_highlights", 0.90, "Extraindo destaques…")
        highlights = await HighlightExtractor(
            llm, max_concurrent=settings.ollama_max_concurrent
        ).extract(session_id, chunks, source_type)
        ai_repo.save_highlights(session_id, source_type, highlights)

        # 7 ── pronto ────────────────────────────────────────────────────────
        self.insights_ready.emit(
            InsightsReadyEvent(session_id=session_id, source_type=stype)
        )

    def stop(self) -> None:
        """Para o AsyncRunner. Chamar no encerramento da aplicação."""
        self._runner.stop()
