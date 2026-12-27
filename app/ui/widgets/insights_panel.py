"""Painel de Insights: Resumo, Tópicos e Destaques de uma sessão."""

from __future__ import annotations

from contextlib import closing
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.config import get_settings
from app.core.events import InsightProgressEvent, InsightsReadyEvent
from app.core.logging import get_logger

log = get_logger(__name__)

_STAGE_LABELS: dict[str, str] = {
    "chunking": "Dividindo em trechos…",
    "summarizing_chunks": "Resumindo trechos…",
    "merging": "Consolidando resumos…",
    "finalizing": "Gerando resumo final…",
    "extracting_topics": "Extraindo tópicos…",
    "extracting_highlights": "Identificando destaques…",
    "done": "Concluído.",
}


def _fmt_seconds(sec: float) -> str:
    mins, s = divmod(int(sec), 60)
    return f"{mins}:{s:02d}"


def _relevance_color(relevance: float) -> str:
    """Cor hex por faixa de relevância."""
    if relevance >= 0.75:
        return "#2e7d32"  # verde
    if relevance >= 0.50:
        return "#f57c00"  # laranja
    return "#546e7a"  # cinza-azulado


def _build_export_md(summary: str, topics: list, highlights: list) -> str:
    lines = ["# Insights\n", "## Resumo\n", summary.strip(), ""]
    if topics:
        lines += ["\n## Tópicos Principais\n"]
        for row in topics:
            pct = int(row["relevance"] * 100)
            lines.append(f"- {row['topic']} ({pct}%)")
    if highlights:
        lines += ["\n## Destaques\n"]
        for row in highlights:
            ts_s = _fmt_seconds(row["start_seconds"])
            ts_e = _fmt_seconds(row["end_seconds"])
            pct = int(row["importance"] * 100)
            lines.append(f"- [{ts_s}–{ts_e}] ⭐{pct}%  {row['content']}")
    return "\n".join(lines)


def _build_export_txt(summary: str, topics: list, highlights: list) -> str:
    import re

    clean = re.sub(r"[#*_`]", "", summary)
    sep = "=" * 40
    lines = ["RESUMO", sep, clean.strip(), ""]
    if topics:
        lines += ["TÓPICOS PRINCIPAIS", sep]
        for row in topics:
            pct = int(row["relevance"] * 100)
            lines.append(f"• {row['topic']} ({pct}%)")
        lines.append("")
    if highlights:
        lines += ["DESTAQUES", sep]
        for row in highlights:
            ts_s = _fmt_seconds(row["start_seconds"])
            ts_e = _fmt_seconds(row["end_seconds"])
            pct = int(row["importance"] * 100)
            lines.append(f"[{ts_s}–{ts_e}] {pct}%  {row['content']}")
    return "\n".join(lines)


class InsightsPanel(QWidget):
    """Widget de 3 estados (idle / processando / pronto) com Resumo, Tópicos e Destaques.

    Sinais
    ------
    generate_requested : (session_id: str, source_type: str)
        Emitido quando o usuário clica em "Gerar Insights".
        Conecte a ``SemanticWorker.generate_insights``.
    """

    generate_requested = Signal(str, str)  # (session_id, source_type)
    cancel_requested = Signal(str, str)
    check_db_requested = Signal(str, str)  # (session_id, source_type)

    _STATE_IDLE = 0
    _STATE_PROCESSING = 1
    _STATE_READY = 2

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._has_previous = False
        self._session_id: str | None = None
        self._source_type: str | None = None
        # Pulse timer mostra "Aguardando IA carregar o modelo… (Ns)"
        # enquanto não recebemos progress real (stage != 'chunking' OU progress > 0.10).
        self._waiting_seconds = 0
        self._waiting_for_llm = False
        self._waiting_timer = QTimer(self)
        self._waiting_timer.setInterval(1000)
        self._waiting_timer.timeout.connect(self._tick_waiting)
        self._build_ui()

    # ── API pública ──────────────────────────────────────────────────────────

    def update_destination(self):
        cfg = get_settings()
        if cfg.llm_provider == "gemini":
            label = f"Google Gemini · {cfg.gemini_model} · envia o texto ao Google"
        else:
            host = urlsplit(cfg.ollama_base_url).hostname
            dest = (
                "neste computador"
                if host in ("localhost", "127.0.0.1", "::1")
                else f"envia o texto para {host}"
            )
            label = f"Ollama · {cfg.ollama_model} · {dest}"
        self.destination.setText(label)

    def load_session(self, session_id: str, source_type: str) -> None:
        """Carrega estado para *session_id*: mostra insights ou estado idle."""
        self.update_destination()
        self._has_previous = False
        self.notice.clear()
        self._session_id = session_id
        self._source_type = source_type
        # estado neutro enquanto aguarda resposta assíncrona da check_db
        self._lbl_idle.setText("Verificando insights existentes…")
        self._btn_gerar.setEnabled(False)
        self._stack.setCurrentIndex(self._STATE_IDLE)
        # solicita verificação assíncrona ao worker
        self.check_db_requested.emit(session_id, source_type)

    @Slot(str, bool, str)
    def apply_check_result(
        self, session_id: str, has_insights: bool, source_type: str | None = None
    ) -> None:
        """Resposta da verificação assíncrona disparada por ``load_session``."""
        if session_id != self._session_id or (source_type and source_type != self._source_type):
            return
        if has_insights:
            self._load_and_show()
        else:
            self._lbl_idle.setText(
                "Insights ainda não gerados para esta sessão.\n"
                "Clique em 'Gerar Insights' para analisar com IA."
            )
            self._btn_gerar.setEnabled(True)
            self._stack.setCurrentIndex(self._STATE_IDLE)

    def clear(self) -> None:
        """Limpa o painel (sem sessão ativa)."""
        self._stop_waiting_pulse()
        self._has_previous = False
        self.notice.clear()
        self.destination.clear()
        self._session_id = None
        self._source_type = None
        self._lbl_idle.setText("Selecione uma sessão para gerar insights.")
        self._btn_gerar.setEnabled(False)
        self._stack.setCurrentIndex(self._STATE_IDLE)

    # ── Slots conectados ao SemanticWorker ───────────────────────────────────

    @Slot(object)
    def apply_progress(self, ev: InsightProgressEvent) -> None:
        if ev.session_id != self._session_id or (
            self._source_type and ev.source_type != self._source_type
        ):
            return
        # Para o pulse assim que recebemos progresso "real" do pipeline
        # (qualquer stage diferente de 'chunking', ou chunking com progress > 0.10).
        is_real = ev.stage != "chunking" or ev.progress > 0.10
        if is_real:
            self._stop_waiting_pulse()
        label = _STAGE_LABELS.get(ev.stage, ev.stage)
        self._lbl_progresso.setText(ev.message or label)
        self._progress_bar.setValue(int(ev.progress * 100))
        self._stack.setCurrentIndex(self._STATE_PROCESSING)

    @Slot(object)
    def apply_ready(self, ev: InsightsReadyEvent) -> None:
        if ev.session_id != self._session_id or (
            self._source_type and ev.source_type != self._source_type
        ):
            return
        self._stop_waiting_pulse()
        self._load_and_show()

    @Slot(str, str, str)
    def apply_error(self, session_id: str, msg: str, source_type: str | None = None) -> None:
        if session_id != self._session_id or (source_type and source_type != self._source_type):
            return
        self._stop_waiting_pulse()
        if self._source_type and self._has_previous:
            self._load_and_show()
            self.notice.setText(self.notice.text() + " · Falha na atualização. " + msg)
            return
        self._lbl_idle.setText(f"⚠  Erro ao gerar insights:\n{msg}")
        self._btn_gerar.setEnabled(True)
        self._stack.setCurrentIndex(self._STATE_IDLE)
        log.error("insights_panel.error", session_id=session_id, msg=msg)

    # ── Construção da UI ─────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.destination = QLabel()
        self.destination.setTextFormat(Qt.TextFormat.PlainText)
        self.destination.setWordWrap(True)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        root.addWidget(self.destination)
        root.addWidget(self.notice)
        self._stack = QStackedWidget()
        root.addWidget(self._stack)

        # ── Page 0: idle ─────────────────────────────────────────────────────
        idle_w = QWidget()
        lay_idle = QVBoxLayout(idle_w)
        lay_idle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay_idle.setSpacing(12)

        self._lbl_idle = QLabel("Selecione uma sessão para gerar insights.")
        self._lbl_idle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_idle.setWordWrap(True)
        self._lbl_idle.setObjectName("insightIdleLabel")

        self._btn_gerar = QPushButton("✨  Gerar Insights")
        self._btn_gerar.setObjectName("primary")
        self._btn_gerar.setMinimumHeight(36)
        self._btn_gerar.setEnabled(False)
        self._btn_gerar.setToolTip(
            "Analisa a transcrição com o provedor selecionado para gerar\n"
            "resumo, tópicos principais e destaques importantes."
        )
        self._btn_gerar.clicked.connect(self._ao_gerar)

        lay_idle.addWidget(self._lbl_idle)
        lay_idle.addWidget(self._btn_gerar, alignment=Qt.AlignmentFlag.AlignCenter)
        self._stack.addWidget(idle_w)

        # ── Page 1: processando ───────────────────────────────────────────────
        proc_w = QWidget()
        lay_proc = QVBoxLayout(proc_w)
        lay_proc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay_proc.setSpacing(8)

        lbl_proc_titulo = QLabel("🔄  Gerando insights via IA local…")
        lbl_proc_titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_proc_titulo.setObjectName("insightProcessingLabel")

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setMinimumWidth(320)

        self._lbl_progresso = QLabel("")
        self._lbl_progresso.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._btn_cancelar = QPushButton("✕  Cancelar")
        self._btn_cancelar.setToolTip("Cancela o processamento em andamento.")
        self._btn_cancelar.clicked.connect(self._ao_cancelar)

        lay_proc.addWidget(lbl_proc_titulo)
        lay_proc.addWidget(self._progress_bar)
        lay_proc.addWidget(self._lbl_progresso)
        lay_proc.addWidget(self._btn_cancelar, alignment=Qt.AlignmentFlag.AlignCenter)
        self._stack.addWidget(proc_w)

        # ── Page 2: pronto ────────────────────────────────────────────────────
        # Barra de ações fixada FORA do scroll (sempre visível)
        ready_outer = QWidget()
        lay_outer = QVBoxLayout(ready_outer)
        lay_outer.setContentsMargins(4, 4, 4, 4)
        lay_outer.setSpacing(4)

        bar = QHBoxLayout()
        lbl_pronto = QLabel("✅  Insights prontos")
        lbl_pronto.setObjectName("insightReadyLabel")
        btn_regenerar = QPushButton("🔄  Regerar")
        btn_regenerar.setToolTip("Atualiza após concluir a nova análise.")
        btn_regenerar.clicked.connect(self._ao_regenerar)
        btn_copiar = QPushButton("📋")
        btn_copiar.setToolTip("Copiar insights para área de transferência")
        btn_copiar.setFixedWidth(32)
        btn_copiar.clicked.connect(lambda: self._ao_exportar("clipboard"))
        btn_exp_md = QPushButton("⬇ .md")
        btn_exp_md.setToolTip("Exportar como Markdown (.md)")
        btn_exp_md.clicked.connect(lambda: self._ao_exportar("md"))
        btn_exp_txt = QPushButton("⬇ .txt")
        btn_exp_txt.setToolTip("Exportar como texto simples (.txt)")
        btn_exp_txt.clicked.connect(lambda: self._ao_exportar("txt"))
        bar.addWidget(lbl_pronto)
        bar.addStretch(1)
        bar.addWidget(btn_copiar)
        bar.addWidget(btn_exp_md)
        bar.addWidget(btn_exp_txt)
        bar.addWidget(btn_regenerar)
        lay_outer.addLayout(bar)

        # Conteúdo rolável
        ready_scroll = QScrollArea()
        ready_scroll.setWidgetResizable(True)
        ready_scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        ready_w = QWidget()
        lay_ready = QVBoxLayout(ready_w)
        lay_ready.setContentsMargins(0, 0, 0, 0)
        lay_ready.setSpacing(6)

        # Resumo
        grp_resumo = QGroupBox("Resumo")
        lay_r = QVBoxLayout(grp_resumo)
        lay_r.setContentsMargins(4, 4, 4, 4)
        self._txt_resumo = QTextEdit()
        self._txt_resumo.setReadOnly(True)
        self._txt_resumo.setMinimumHeight(80)
        lay_r.addWidget(self._txt_resumo)
        lay_ready.addWidget(grp_resumo)

        # Tópicos
        grp_topicos = QGroupBox("Tópicos Principais")
        lay_t = QVBoxLayout(grp_topicos)
        lay_t.setContentsMargins(4, 4, 4, 4)
        self._lbl_topicos = QLabel()
        self._lbl_topicos.setWordWrap(True)
        self._lbl_topicos.setTextFormat(Qt.TextFormat.RichText)
        lay_t.addWidget(self._lbl_topicos)
        lay_ready.addWidget(grp_topicos)

        # Destaques
        grp_hl = QGroupBox("Destaques")
        lay_h = QVBoxLayout(grp_hl)
        lay_h.setContentsMargins(4, 4, 4, 4)
        self._lst_destaques = QListWidget()
        self._lst_destaques.setMaximumHeight(130)
        self._lst_destaques.setAlternatingRowColors(True)
        lay_h.addWidget(self._lst_destaques)
        lay_ready.addWidget(grp_hl)

        ready_scroll.setWidget(ready_w)
        lay_outer.addWidget(ready_scroll)
        self._stack.addWidget(ready_outer)

    # ── Slots privados ────────────────────────────────────────────────────────

    @Slot()
    def _ao_gerar(self) -> None:
        if self._session_id and self._source_type:
            self._btn_cancelar.setEnabled(True)
            self._progress_bar.setValue(0)
            self._lbl_progresso.setText("Iniciando…")
            self._stack.setCurrentIndex(self._STATE_PROCESSING)
            self._start_waiting_pulse()
            self.generate_requested.emit(self._session_id, self._source_type)

    @Slot()
    def _ao_cancelar(self) -> None:
        if not self._session_id:
            return
        self._stop_waiting_pulse()
        self._lbl_progresso.setText("Cancelando…")
        self._btn_cancelar.setEnabled(False)
        self.cancel_requested.emit(self._session_id, self._source_type)

    def _ao_exportar(self, fmt: str) -> None:
        """Exporta insights como .md, .txt ou copia para clipboard."""
        if not self._session_id:
            return
        try:
            from app.database.connection import get_connection
            from app.repositories.ai_repository import AIRepository

            with closing(get_connection()) as conn:
                repo = AIRepository(conn, self._source_type)
                summary = repo.get_final_summary(self._session_id) or ""
                topics = repo.get_topics(self._session_id)
                highlights = repo.get_highlights(self._session_id)
                analyzed, current = repo.revisions(self._session_id)

        except Exception as exc:  # noqa: BLE001
            log.error("insights_panel.export_failed", exc=str(exc))
            return

        if analyzed != current:
            summary = f"Análise da versão {analyzed} · transcrição atual v{current}\n\n{summary}"
        if fmt == "clipboard":
            text = _build_export_txt(summary, topics, highlights)
            QGuiApplication.clipboard().setText(text)
            return

        if fmt == "md":
            text = _build_export_md(summary, topics, highlights)
            filter_str = "Markdown (*.md)"
            default = f"insights_{self._session_id[:8]}.md"
        else:
            text = _build_export_txt(summary, topics, highlights)
            filter_str = "Texto (*.txt)"
            default = f"insights_{self._session_id[:8]}.txt"

        path, _ = QFileDialog.getSaveFileName(self, "Exportar Insights", default, filter_str)
        if path:
            Path(path).write_text(text, encoding="utf-8")
            log.info("insights_panel.exported", path=path)

    @Slot()
    def _ao_regenerar(self) -> None:
        if not self._session_id:
            return
        self._progress_bar.setValue(0)
        self._lbl_progresso.setText("Iniciando…")
        self._btn_cancelar.setEnabled(True)
        self._stack.setCurrentIndex(self._STATE_PROCESSING)
        self._start_waiting_pulse()
        if self._source_type:
            self.generate_requested.emit(self._session_id, self._source_type)

    # ── Pulse "Aguardando IA carregar o modelo" ──────────────────────────────

    def _start_waiting_pulse(self) -> None:
        self._waiting_seconds = 0
        self._waiting_for_llm = True
        self._btn_cancelar.setEnabled(True)
        self._tick_waiting()
        self._waiting_timer.start()

    def _stop_waiting_pulse(self) -> None:
        if self._waiting_timer.isActive():
            self._waiting_timer.stop()
        self._waiting_for_llm = False

    @Slot()
    def _tick_waiting(self) -> None:
        if not self._waiting_for_llm:
            return
        self._waiting_seconds += 1
        self._lbl_progresso.setText(
            f"🔄 Aguardando IA carregar o modelo… ({self._waiting_seconds}s)"
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _load_and_show(self) -> None:
        if not self._session_id:
            return
        try:
            from app.database.connection import get_connection
            from app.repositories.ai_repository import AIRepository

            with closing(get_connection()) as conn:
                repo = AIRepository(conn, self._source_type)
                summary = repo.get_final_summary(self._session_id) or ""
                topics = repo.get_topics(self._session_id)
                highlights = repo.get_highlights(self._session_id)
                analyzed, current = repo.revisions(self._session_id)

        except Exception as exc:  # noqa: BLE001
            log.error("insights_panel.load_failed", exc=str(exc))
            self._has_previous = False
            self.apply_error(self._session_id or "", str(exc))
            return

        self._has_previous = bool(summary)
        self.notice.setText(
            f"⚠ Análise desatualizada · versão {analyzed}, texto atual {current}. Clique em Regerar para atualizar."
            if analyzed != current
            else ""
        )
        # Resumo — renderiza markdown
        self._txt_resumo.setPlainText(summary)

        # Tópicos — chips HTML
        if topics:
            chips: list[str] = []
            for row in topics:
                relevance = int(row["relevance"] * 100)
                color = _relevance_color(row["relevance"])
                chips.append(
                    f'<span style="background:{color};color:#fff;border-radius:4px;'
                    f'padding:2px 7px;margin:2px;white-space:nowrap;">'
                    f"{escape(row['topic'])} <small>({relevance}%)</small></span>"
                )
            self._lbl_topicos.setText("&nbsp;".join(chips))
        else:
            self._lbl_topicos.setText("—")

        # Destaques
        self._lst_destaques.clear()
        for row in highlights:
            ts_s = _fmt_seconds(row["start_seconds"])
            ts_e = _fmt_seconds(row["end_seconds"])
            pct = int(row["importance"] * 100)
            self._lst_destaques.addItem(
                QListWidgetItem(f"[{ts_s}–{ts_e}] ⭐{pct}%  {row['content']}")
            )

        self._stack.setCurrentIndex(self._STATE_READY)
        log.debug("insights_panel.ready", session_id=self._session_id)
