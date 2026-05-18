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
    insights_check_result = Signal(str, bool)  # (session_id, has_insights)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._runner = AsyncRunner()
        self._runner.start()
        self._active_jobs: dict[str, object] = {}  # session_id -> SemanticJob

    @Slot(str, str)
    def generate_insights(self, session_id: str, source_type: str) -> None:
        """Inicia o pipeline completo para *session_id*. Retorna imediatamente."""
        fut = self._runner.submit(self._run_pipeline(session_id, source_type))
        fut.add_done_callback(lambda f: self._on_done(session_id, f))

    @Slot(str)
    def cancel_insights(self, session_id: str) -> None:
        """Cancela o job ativo da sessão (se houver)."""
        job = self._active_jobs.get(session_id)
        if job is None:
            return
        cancel = getattr(job, "cancel", None)
        if callable(cancel):
            cancel()
            log.info("semantic_worker.cancelled", session_id=session_id)

    @Slot(str, str)
    def check_insights(self, session_id: str, source_type: str) -> None:
        """Verifica de forma assíncrona se há insights persistidos.

        Emite ``insights_check_result(session_id, has_insights)`` ao concluir.
        Executa I/O em thread separada via AsyncRunner.
        """
        async def _do() -> None:
            try:
                from app.database.connection import get_connection
                from app.repositories.ai_repository import AIRepository

                def _check() -> bool:
                    conn = get_connection()
                    repo = AIRepository(conn)
                    return repo.insights_ready(session_id)

                has = await asyncio.to_thread(_check)
                self.insights_check_result.emit(session_id, has)
            except Exception as exc:  # noqa: BLE001
                log.debug("semantic_worker.check_failed", session_id=session_id, error=str(exc))
                self.insights_check_result.emit(session_id, False)

        self._runner.submit(_do())

    def _on_done(self, session_id: str, fut: "asyncio.Future[None]") -> None:
        self._active_jobs.pop(session_id, None)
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
        from app.llm.factory import create_llm_provider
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

        # 0 ── health-check do provider (feedback imediato na UI) ─────────────
        provider_label = "Gemini" if settings.llm_provider == "gemini" else "Ollama"
        _progress("chunking", 0.02, f"Verificando {provider_label}…")
        try:
            llm = create_llm_provider(settings)
        except ValueError as exc:
            self.insights_error.emit(session_id, str(exc))
            return

        if not await llm.is_available():
            if settings.llm_provider == "ollama":
                msg = "Ollama não está rodando. Inicie com: ollama serve"
            else:
                msg = "Gemini inacessível. Verifique GEMINI_API_KEY e conectividade."
            self.insights_error.emit(session_id, msg)
            # fecha cliente se suportado
            close = getattr(llm, "close", None)
            if callable(close):
                try:
                    await close()
                except Exception:  # noqa: BLE001
                    pass
            return

        # 1 ── carrega segmentos ─────────────────────────────────────────────
        _progress("chunking", 0.05, "Carregando transcrição…")
        detail = SessionService().get_session_detail(source_type, session_id)
        if not detail.segments:
            _progress("done", 1.0, "Sem segmentos para processar.")
            close = getattr(llm, "close", None)
            if callable(close):
                try:
                    await close()
                except Exception:  # noqa: BLE001
                    pass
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

        model_name = (
            settings.gemini_model
            if settings.llm_provider == "gemini"
            else settings.ollama_model
        )

        try:
            # 3 ── sumarização hierárquica ───────────────────────────────────
            pipeline = SummarizationPipeline(
                llm,
                max_concurrent=settings.ollama_max_concurrent,
                model_name=model_name,
                on_progress=lambda ev: self.insight_progress.emit(ev),
            )
            job = SemanticJob(
                id=f"{session_id[:8]}_ui",
                session_id=session_id,
                source_type=stype,
                chunks=chunks,
            )
            self._active_jobs[session_id] = job
            summ_result = await pipeline.run(job)
            ai_repo.save_summaries(summ_result)

            # 4 ── tópicos ───────────────────────────────────────────────────
            _progress("extracting_topics", 0.80, "Extraindo tópicos…")
            topics = await TopicExtractor(llm).extract(
                session_id, summ_result.final_summary, source_type
            )
            ai_repo.save_topics(session_id, source_type, topics)

            # 5 ── highlights ────────────────────────────────────────────────
            _progress("extracting_highlights", 0.90, "Extraindo destaques…")
            highlights = await HighlightExtractor(
                llm, max_concurrent=settings.ollama_max_concurrent
            ).extract(session_id, chunks, source_type)
            ai_repo.save_highlights(session_id, source_type, highlights)

            # 6 ── pronto ────────────────────────────────────────────────────
            self.insights_ready.emit(
                InsightsReadyEvent(session_id=session_id, source_type=stype)
            )
        finally:
            close = getattr(llm, "close", None)
            if callable(close):
                try:
                    await close()
                except Exception:  # noqa: BLE001
                    pass

    def stop(self) -> None:
        """Para o AsyncRunner. Chamar no encerramento da aplicação."""
        self._runner.stop()
