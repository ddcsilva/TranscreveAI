"""Painel de insights: resumo, tópicos e destaques de uma sessão."""

from __future__ import annotations

import re
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFontMetricsF, QGuiApplication, QPainter, QTextDocument
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.config import get_settings
from app.core.events import InsightProgressEvent, InsightsReadyEvent
from app.core.logging import get_logger
from app.database.connection import get_connection
from app.repositories.ai_repository import AIRepository
from app.ui.formatting import duration
from app.ui.theme import theme
from app.ui.widgets.controls import button, label, swipe

log = get_logger(__name__)

_STAGE_LABELS: dict[str, str] = {
    "chunking": "Dividindo o texto",
    "summarizing_chunks": "Resumindo os trechos",
    "merging": "Juntando os resumos",
    "finalizing": "Escrevendo o resumo",
    "extracting_topics": "Separando os tópicos",
    "extracting_highlights": "Procurando os destaques",
    "done": "Concluído",
}


def _build_export_md(summary: str, topics: list, highlights: list) -> str:
    lines = ["# Insights\n", "## Resumo\n", summary.strip(), ""]
    if topics:
        lines += ["\n## Tópicos principais\n"]
        lines += [f"- {row['topic']} ({int(row['relevance'] * 100)}%)" for row in topics]
    if highlights:
        lines += ["\n## Destaques\n"]
        for row in highlights:
            span = f"{duration(row['start_seconds'])}–{duration(row['end_seconds'])}"
            lines.append(f"- [{span}] {row['content']} ({int(row['importance'] * 100)}%)")
    return "\n".join(lines)


def _build_export_txt(summary: str, topics: list, highlights: list) -> str:
    lines = ["RESUMO", "=" * 40, re.sub(r"[#*_`]", "", summary).strip(), ""]
    if topics:
        lines += ["TÓPICOS PRINCIPAIS", "=" * 40]
        lines += [f"- {row['topic']} ({int(row['relevance'] * 100)}%)" for row in topics]
        lines.append("")
    if highlights:
        lines += ["DESTAQUES", "=" * 40]
        for row in highlights:
            span = f"{duration(row['start_seconds'])}–{duration(row['end_seconds'])}"
            lines.append(f"[{span}] {row['content']} ({int(row['importance'] * 100)}%)")
    return "\n".join(lines)


def _summary_html(markdown: str) -> str:
    """O texto vem de um modelo de linguagem: sem HTML e sem imagens externas."""
    document = QTextDocument()
    document.setDefaultFont(theme.font(16))
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    document.setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownNoHTML)
    # A fonte embutida vai até o peso 600. Acima disso o Qt engrossaria as letras.
    return document.toHtml().replace("font-weight:700", "font-weight:600")


class _Stamp(QWidget):
    """Horário grifado de um destaque."""

    def __init__(self, seconds: float) -> None:
        super().__init__()
        self._text = duration(seconds)
        metrics = QFontMetricsF(theme.font(13, 600))
        self.setFixedSize(int(metrics.horizontalAdvance(self._text)) + 16, 24)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        area = QRectF(self.rect()).adjusted(4, 2, -4, -2)
        swipe(painter, area, theme.color("marker"))
        painter.setFont(theme.font(13, 600))
        painter.setPen(theme.color("on_marker"))
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self._text)


class _Highlight(QWidget):
    clicked = Signal(float)

    def __init__(self, seconds: float, text: str) -> None:
        super().__init__()
        self._seconds = seconds
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Ir para este trecho")
        self.setAccessibleName(f"{duration(seconds)}, {text}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(10)
        layout.addWidget(_Stamp(seconds), alignment=Qt.AlignmentFlag.AlignTop)
        content = label(text, "reading", wrap=True)
        content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(content, 1)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._seconds)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self._seconds)
        else:
            super().keyPressEvent(event)


class InsightsPanel(QWidget):
    """Três estados: sem análise, processando e pronto.

    ``generate_requested`` leva (session_id, source_type) ao ``SemanticWorker``.
    """

    generate_requested = Signal(str, str)
    cancel_requested = Signal(str, str)
    check_db_requested = Signal(str, str)
    seek_requested = Signal(float)

    _STATE_IDLE = 0
    _STATE_PROCESSING = 1
    _STATE_READY = 2

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._has_previous = False
        self._session_id: str | None = None
        self._source_type: str | None = None
        # O primeiro uso carrega o modelo de IA, sem progresso para mostrar.
        self._waiting_seconds = 0
        self._waiting_timer = QTimer(self)
        self._waiting_timer.setInterval(1000)
        self._waiting_timer.timeout.connect(self._tick_waiting)
        self._build_ui()

    # ── API pública ───────────────────────────────────────────────────────

    def update_destination(self) -> None:
        cfg = get_settings()
        if cfg.llm_provider == "gemini":
            text = f"Usa o {cfg.gemini_model} e envia o texto ao Google."
        else:
            host = urlsplit(cfg.ollama_base_url).hostname
            if host in ("localhost", "127.0.0.1", "::1"):
                text = f"Usa o {cfg.ollama_model} neste computador."
            else:
                text = f"Usa o {cfg.ollama_model} e envia o texto para {host}."
        self.destination.setText(text)

    def load_session(self, session_id: str, source_type: str) -> None:
        """Mostra a análise salva de *session_id*, ou o convite para gerar."""
        self._stop_waiting()
        self.update_destination()
        self._has_previous = False
        self.notice.clear()
        self.notice.hide()
        self._session_id = session_id
        self._source_type = source_type
        self._lbl_idle.setText("Verificando…")
        self._btn_gerar.setEnabled(False)
        self._stack.setCurrentIndex(self._STATE_IDLE)
        self.check_db_requested.emit(session_id, source_type)

    def refresh(self) -> None:
        """Depois de editar o texto, avisa se a análise ficou para trás."""
        if self._stack.currentIndex() == self._STATE_READY:
            self._load_and_show()

    @Slot(str, bool, str)
    def apply_check_result(
        self, session_id: str, has_insights: bool, source_type: str | None = None
    ) -> None:
        if session_id != self._session_id or (source_type and source_type != self._source_type):
            return
        if self._stack.currentIndex() == self._STATE_PROCESSING:
            return
        if has_insights:
            self._load_and_show()
        else:
            self._lbl_idle.setText("Resumo, tópicos e destaques desta sessão, escritos por IA.")
            self._btn_gerar.setEnabled(True)
            self._stack.setCurrentIndex(self._STATE_IDLE)

    def clear(self) -> None:
        self._stop_waiting()
        self._has_previous = False
        self.notice.clear()
        self.notice.hide()
        self.destination.clear()
        self._session_id = None
        self._source_type = None
        self._lbl_idle.setText("Abra uma sessão para gerar insights.")
        self._btn_gerar.setEnabled(False)
        self._stack.setCurrentIndex(self._STATE_IDLE)

    # ── Slots do SemanticWorker ───────────────────────────────────────────

    @Slot(object)
    def apply_progress(self, ev: InsightProgressEvent) -> None:
        if ev.session_id != self._session_id or (
            self._source_type and ev.source_type != self._source_type
        ):
            return
        if ev.stage != "chunking" or ev.progress > 0.10:
            self._stop_waiting()
        self._lbl_progresso.setText(ev.message or _STAGE_LABELS.get(ev.stage, ev.stage))
        self._progress_bar.setValue(int(ev.progress * 100))
        self._stack.setCurrentIndex(self._STATE_PROCESSING)

    @Slot(object)
    def apply_ready(self, ev: InsightsReadyEvent) -> None:
        if ev.session_id != self._session_id or (
            self._source_type and ev.source_type != self._source_type
        ):
            return
        self._stop_waiting()
        self._load_and_show()

    @Slot(str, str, str)
    def apply_error(self, session_id: str, msg: str, source_type: str | None = None) -> None:
        if session_id != self._session_id or (source_type and source_type != self._source_type):
            return
        self._stop_waiting()
        if self._source_type and self._has_previous:
            self._load_and_show()
            self._show_notice(f"{self.notice.text()} A atualização falhou. {msg}".strip())
            return
        self._lbl_idle.setText(f"Não foi possível gerar os insights. {msg}")
        self._btn_gerar.setEnabled(True)
        self._stack.setCurrentIndex(self._STATE_IDLE)
        log.error("insights_panel.error", session_id=session_id, msg=msg)

    # ── Construção ────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(8)
        self.notice = label("", "error", wrap=True)
        self.notice.hide()
        root.addWidget(self.notice)
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)
        self.destination = label("", "small", wrap=True)

        idle = QWidget()
        layout = QVBoxLayout(idle)
        layout.setSpacing(14)
        layout.addStretch(1)
        self._lbl_idle = label("Abra uma sessão para gerar insights.", wrap=True)
        self._lbl_idle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._lbl_idle)
        self._btn_gerar = button("Gerar insights", self._ao_gerar, kind="primary")
        self._btn_gerar.setEnabled(False)
        layout.addWidget(self._btn_gerar, alignment=Qt.AlignmentFlag.AlignCenter)
        self.destination.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.destination)
        layout.addStretch(2)
        self._stack.addWidget(idle)

        processing = QWidget()
        layout = QVBoxLayout(processing)
        layout.setSpacing(12)
        layout.addStretch(1)
        self._lbl_progresso = label()
        self._lbl_progresso.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._lbl_progresso)
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setFixedWidth(300)
        layout.addWidget(self._progress_bar, alignment=Qt.AlignmentFlag.AlignCenter)
        self._btn_cancelar = button("Cancelar", self._ao_cancelar)
        layout.addWidget(self._btn_cancelar, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(2)
        self._stack.addWidget(processing)

        ready = QWidget()
        outer = QVBoxLayout(ready)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 12, 0)
        layout.setSpacing(6)
        self._summary = QLabel()
        self._summary.setTextFormat(Qt.TextFormat.RichText)
        self._summary.setWordWrap(True)
        self._summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        layout.addWidget(label("Resumo", "section"))
        layout.addWidget(self._summary)
        self._highlights_title = label("Destaques", "section")
        layout.addSpacing(12)
        layout.addWidget(self._highlights_title)
        self._highlights = QVBoxLayout()
        self._highlights.setSpacing(0)
        layout.addLayout(self._highlights)
        self._topics_title = label("Tópicos", "section")
        layout.addSpacing(12)
        layout.addWidget(self._topics_title)
        self._topics = label("", "reading", wrap=True)
        layout.addWidget(self._topics)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        actions.addWidget(button("Gerar de novo", self._ao_gerar, icon="retry"))
        actions.addStretch(1)
        actions.addWidget(
            button("Copiar", lambda: self._ao_exportar("clipboard"), kind="quiet", icon="copy")
        )
        actions.addWidget(
            button("Salvar…", lambda: self._ao_exportar("file"), kind="quiet", icon="export")
        )
        outer.addLayout(actions)
        self._stack.addWidget(ready)

    # ── Ações ─────────────────────────────────────────────────────────────

    def _ao_gerar(self) -> None:
        if not (self._session_id and self._source_type):
            return
        self._progress_bar.setValue(0)
        self._btn_cancelar.setEnabled(True)
        self._stack.setCurrentIndex(self._STATE_PROCESSING)
        self._waiting_seconds = 0
        self._tick_waiting()
        self._waiting_timer.start()
        self.generate_requested.emit(self._session_id, self._source_type)

    def _ao_cancelar(self) -> None:
        if not self._session_id:
            return
        self._stop_waiting()
        self._lbl_progresso.setText("Cancelando…")
        self._btn_cancelar.setEnabled(False)
        self.cancel_requested.emit(self._session_id, self._source_type)

    def _show_notice(self, text: str) -> None:
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def _read(self):
        with closing(get_connection()) as conn:
            repo = AIRepository(conn, self._source_type)
            return (
                repo.get_final_summary(self._session_id) or "",
                repo.get_topics(self._session_id),
                repo.get_highlights(self._session_id),
                *repo.revisions(self._session_id),
            )

    def _ao_exportar(self, target: str) -> None:
        if not self._session_id:
            return
        try:
            summary, topics, highlights, analyzed, current = self._read()
            if analyzed != current:
                summary = f"Análise da versão {analyzed}. O texto atual é a {current}.\n\n{summary}"
            if target == "clipboard":
                QGuiApplication.clipboard().setText(_build_export_txt(summary, topics, highlights))
                return
            path, chosen = QFileDialog.getSaveFileName(
                self,
                "Salvar insights",
                str(get_settings().exports_dir / "insights.md"),
                "Markdown (*.md);;Texto (*.txt)",
            )
            if not path:
                return
            as_text = path.lower().endswith(".txt") or (
                "*.txt" in chosen and not path.lower().endswith(".md")
            )
            build = _build_export_txt if as_text else _build_export_md
            Path(path).write_text(build(summary, topics, highlights), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log.error("insights_panel.export_failed", error=str(exc))
            self._show_notice(f"Não foi possível salvar os insights. {exc}")

    # ── Espera pelo modelo ────────────────────────────────────────────────

    def _stop_waiting(self) -> None:
        self._waiting_timer.stop()

    @Slot()
    def _tick_waiting(self) -> None:
        self._lbl_progresso.setText(f"Aguardando a IA carregar o modelo, {self._waiting_seconds} s")
        self._waiting_seconds += 1

    # ── Conteúdo ──────────────────────────────────────────────────────────

    def _load_and_show(self) -> None:
        if not self._session_id:
            return
        try:
            summary, topics, highlights, analyzed, current = self._read()
        except Exception as exc:  # noqa: BLE001
            log.error("insights_panel.load_failed", error=str(exc))
            self._has_previous = False
            self.apply_error(self._session_id, str(exc))
            return
        self._has_previous = bool(summary)
        self._show_notice(
            "Análise desatualizada: o texto mudou depois dela. Gere de novo para atualizar."
            if analyzed != current
            else ""
        )
        self._summary.setText(_summary_html(summary))
        self._topics.setText(", ".join(row["topic"] for row in topics))
        self._topics.setToolTip(
            "\n".join(
                f"{row['topic']}: relevância {int(row['relevance'] * 100)}%" for row in topics
            )
        )
        self._topics_title.setVisible(bool(topics))
        while item := self._highlights.takeAt(0):
            item.widget().deleteLater()
        for row in highlights:
            line = _Highlight(row["start_seconds"], row["content"])
            line.clicked.connect(self.seek_requested)
            self._highlights.addWidget(line)
        self._highlights_title.setVisible(bool(highlights))
        self._stack.setCurrentIndex(self._STATE_READY)
