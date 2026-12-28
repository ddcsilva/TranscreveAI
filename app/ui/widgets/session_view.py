"""Uma sessão aberta: cabeçalho, texto com áudio, insights e ações."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QMenu,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.database.session_service import SessionDetail
from app.ui import formatting
from app.ui.widgets.controls import button, label, rule
from app.ui.widgets.insights_panel import InsightsPanel
from app.ui.widgets.session_list import LiveJob
from app.ui.widgets.speech_editor import SpeechEditor

TEXT_TAB, INSIGHTS_TAB = 0, 1


class SessionView(QStackedWidget):
    """Página 0: orientação. Página 1: sessão."""

    export_requested = Signal()
    cancel_requested = Signal()
    retry_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.detail: SessionDetail | None = None
        self.build_menu: Callable[[QMenu], None] = lambda _menu: None
        self._build_empty()
        self._build_session()
        self.show_message("Escolha uma sessão na lista.")

    # ── Construção ────────────────────────────────────────────────────────

    def _build_empty(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        self.message = label("", "muted", wrap=True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.message)
        self.addWidget(page)

    def _build_session(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 22, 24, 14)
        layout.setSpacing(0)
        self.title = label("", "title", wrap=True)
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.title)
        layout.addSpacing(4)
        self.meta = label("", "muted", wrap=True)
        layout.addWidget(self.meta)

        self.strip = QWidget()
        line = QHBoxLayout(self.strip)
        line.setContentsMargins(0, 14, 0, 0)
        line.setSpacing(12)
        column = QVBoxLayout()
        column.setSpacing(8)
        self.problem = label("", "error", wrap=True)
        column.addWidget(self.problem)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Progresso da transcrição")
        column.addWidget(self.progress)
        line.addLayout(column, 1)
        self.cancel_button = button("Cancelar", self.cancel_requested.emit)
        line.addWidget(self.cancel_button)
        self.retry_button = button("Tentar de novo", self.retry_requested.emit, icon="retry")
        line.addWidget(self.retry_button)
        layout.addWidget(self.strip)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 12, 0, 0)
        bar.setSpacing(4)
        self.text_tab = button("Texto", lambda: self.show_tab(TEXT_TAB), kind="tab")
        self.insights_tab = button("Insights", lambda: self.show_tab(INSIGHTS_TAB), kind="tab")
        self._tabs = QButtonGroup(self)
        for tab in (self.text_tab, self.insights_tab):
            tab.setCheckable(True)
            self._tabs.addButton(tab)
            bar.addWidget(tab)
        self.text_tab.setChecked(True)
        bar.addStretch(1)
        self.save_status = label("", "small")
        bar.addWidget(self.save_status)
        bar.addSpacing(6)
        self.find_button = button(kind="quiet", icon="search", tip="Localizar no texto (Ctrl+F)")
        bar.addWidget(self.find_button)
        self.export_button = button("Exportar", self.export_requested.emit, icon="export")
        bar.addWidget(self.export_button)
        self.more_button = button(kind="quiet", icon="more", tip="Mais ações")
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.more_button.setMenu(self.menu)
        bar.addWidget(self.more_button)
        layout.addLayout(bar)
        layout.addWidget(rule())

        self.editor = SpeechEditor()
        self.editor.status.connect(self.save_status.setText)
        self.find_button.clicked.connect(lambda _=False: self.open_find())
        self.insights = InsightsPanel()
        self.insights.seek_requested.connect(self._seek)
        self.editor.saved.connect(lambda _: self.insights.refresh())
        self.empty_text = label("", "muted", wrap=True)
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._body = QStackedWidget()
        for widget in (self.editor, self.insights, self.empty_text):
            self._body.addWidget(widget)
        layout.addWidget(self._body, 1)
        self.addWidget(page)

    def _fill_menu(self) -> None:
        self.menu.clear()
        self.build_menu(self.menu)

    # ── Estados ───────────────────────────────────────────────────────────

    def show_message(self, text: str) -> None:
        self.detail = None
        self.editor.clear()
        self.insights.clear()
        self.message.setText(text)
        self.setCurrentIndex(0)

    def show_detail(self, detail: SessionDetail, query: str = "") -> None:
        row = detail.row
        self.detail = detail
        self.title.setText(formatting.session_title(row.source_type, row.title, row.started_at))
        self.meta.setText(self._describe(detail))
        self._show_state(row.status, row.error)
        self.editor.load(detail)
        self.insights.load_session(row.source_id, row.source_type)
        ended = row.status in ("completed", "finished", "partial", "failed")
        has_text = bool(detail.segments)
        self.export_button.setEnabled(ended and has_text)
        self.find_button.setEnabled(has_text)
        self.insights_tab.setEnabled(ended and has_text)
        self.empty_text.setText(
            {
                "cancelled": "Transcrição cancelada antes do fim.",
                "failed": "Nenhum texto foi salvo.",
                "running": "Em andamento em outra janela do aplicativo.",
            }.get(row.status, "Nenhuma fala reconhecida nesta sessão.")
        )
        # Uma gravação sem fala reconhecida ainda pode ter áudio para ouvir.
        self._has_body = has_text or bool(detail.audio_count)
        if not self.insights_tab.isEnabled():
            self.text_tab.setChecked(True)
        self.show_tab(INSIGHTS_TAB if self.insights_tab.isChecked() else TEXT_TAB)
        if query:
            self.show_tab(TEXT_TAB)
            self.editor.search(query)
        else:
            self.editor.close_find()
        self.setCurrentIndex(1)

    def show_job(self, job: LiveJob) -> None:
        self.detail = None
        row = job.row
        self.title.setText(formatting.session_title("batch", row.title, None))
        self.editor.show_live(job.segments)
        self.editor.close_find()
        self.insights.clear()
        self.save_status.clear()
        for widget in (self.export_button, self.find_button, self.insights_tab):
            widget.setEnabled(False)
        self._has_body = True
        self.text_tab.setChecked(True)
        self.show_tab(TEXT_TAB)
        self.update_job(job)
        self.setCurrentIndex(1)

    def update_job(self, job: LiveJob) -> None:
        self.meta.setText(job.message or job.caption)
        if job.message:
            self.meta.setText(f"{job.caption}. {job.message}")
        self.problem.hide()
        self.retry_button.hide()
        self.progress.show()
        self.progress.setValue(round(job.progress * 100))
        self.cancel_button.show()
        self.cancel_button.setEnabled(job.status != "cancelling")
        self.strip.show()

    def _show_state(self, status: str, error: str | None) -> None:
        text = {
            "failed": error or "A transcrição falhou.",
            "partial": "Sessão incompleta. Confira o áudio e o texto antes de usar.",
        }.get(status, "")
        self.problem.setText(text)
        self.problem.setVisible(bool(text))
        self.progress.hide()
        self.cancel_button.hide()
        batch = self.detail is not None and self.detail.row.source_type == "batch"
        self.retry_button.setVisible(batch and status in ("failed", "cancelled"))
        self.strip.setVisible(bool(text) or self.retry_button.isVisibleTo(self.strip))

    @staticmethod
    def _describe(detail: SessionDetail) -> str:
        row = detail.row
        parts = [formatting.when(formatting.parse_time(row.started_at))]
        if row.duration_sec:
            parts.append(formatting.length(row.duration_sec))
        if row.language:
            parts.append(formatting.language(row.language).lower())
        if row.source_type == "batch" and row.provider:
            parts.append(f"modelo {row.provider}")
        text = ", ".join(parts)
        if detail.audio_count:
            if detail.protected:
                text += ". Áudio protegido"
            elif detail.expires:
                text += f". Áudio guardado até {detail.expires}"
        return text

    # ── Ações ─────────────────────────────────────────────────────────────

    def show_tab(self, tab: int) -> None:
        (self.insights_tab if tab == INSIGHTS_TAB else self.text_tab).setChecked(True)
        if tab == TEXT_TAB and not self._has_body:
            self._body.setCurrentWidget(self.empty_text)
        else:
            self._body.setCurrentIndex(tab)

    def open_find(self) -> None:
        self.show_tab(TEXT_TAB)
        self.editor.open_find()

    def _seek(self, seconds: float) -> None:
        self.show_tab(TEXT_TAB)
        self.editor.go_to(seconds)
