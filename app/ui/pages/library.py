"""Biblioteca: a fila de arquivos e o histórico numa lista só, com a sessão ao lado."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.events import JobStatus, JobStatusEvent, ProgressEvent, SegmentEvent
from app.core.logging import get_logger
from app.database.connection import get_connection
from app.database.library import remove_audio
from app.database.session_service import SessionRow, SessionService, fold
from app.transcription.schemas import TranscriptionParams
from app.ui import formatting
from app.ui.tasks import Tasks
from app.ui.theme import ROOT, theme
from app.ui.widgets.controls import button, label
from app.ui.widgets.export_dialog import ExportDialog
from app.ui.widgets.session_list import ROW, Key, LiveJob, SessionList, key_of
from app.ui.widgets.session_view import SessionView
from app.workers.job_queue import JobQueue
from app.workers.semantic_worker import SemanticWorker

log = get_logger(__name__)

PAGE_SIZE = 100
_FILTERS = [("Todas", None), ("Arquivos", "batch"), ("Gravações", "realtime")]


def _fetch(search: str, kind: str | None, limit: int) -> tuple[list[SessionRow], bool]:
    with closing(SessionService()) as svc:
        rows = svc.list_sessions(search=search or None, kind=kind, limit=limit + 1)
    return rows[:limit], len(rows) > limit


def _detail(key: Key):
    with closing(SessionService()) as svc:
        return svc.get_session_detail(*key)


def _delete(key: Key) -> int:
    with closing(SessionService()) as svc:
        svc.delete_session(*key)
        return svc.pending_removals()


def _change_audio(sid: str, *, remove: bool, protect: bool) -> int:
    with closing(get_connection()) as conn:
        if remove:
            return remove_audio(conn, sid)
        conn.execute("UPDATE recording_tracks SET protected=? WHERE session_id=?", (protect, sid))
        return 0


class LibraryPage(QWidget):
    # (texto, é erro, rótulo da ação, função da ação)
    notify = Signal(str, bool, str, object)
    add_requested = Signal()
    record_requested = Signal()
    activity = Signal(str)

    def __init__(self, queue: JobQueue, params: Callable[[], TranscriptionParams]) -> None:
        super().__init__()
        self.queue = queue
        self._params = params
        self.auto_insights: Callable[[], bool] = lambda: False
        self.tasks = Tasks(self)
        self.key: Key | None = None
        self._loading: Key | None = None
        self._limit = PAGE_SIZE
        self._request = 0
        self._loaded = False
        self.semantic = SemanticWorker(self)
        self._build_ui()
        self._connect()
        self.refresh()

    @property
    def jobs(self) -> dict[str, LiveJob]:
        return self.list.sessions.jobs

    # ── Construção ────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._stack = QStackedWidget()
        layout.addWidget(self._stack)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        splitter.setChildrenCollapsible(False)
        side = QWidget()
        side.setMinimumWidth(260)
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 18, 0, 0)
        column.setSpacing(8)
        top = QHBoxLayout()
        top.setContentsMargins(16, 0, 16, 0)
        top.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar")
        self.search.setToolTip(
            'Procura no texto e no nome dos arquivos. Use "aspas" para a frase exata. (Ctrl+F)'
        )
        self.search.setClearButtonEnabled(True)
        self.search.setAcceptDrops(False)
        top.addWidget(self.search, 1)
        top.addWidget(
            button(
                "Adicionar",
                self.add_requested.emit,
                kind="primary",
                icon="add",
                tip="Adicionar áudio ou vídeo (Ctrl+O)",
            )
        )
        column.addLayout(top)
        filters = QHBoxLayout()
        filters.setContentsMargins(18, 0, 16, 0)
        filters.setSpacing(0)
        self._filters = QButtonGroup(self)
        for i, (title, _) in enumerate(_FILTERS):
            tab = button(title, self._filter_changed, kind="tab")
            tab.setCheckable(True)
            tab.setChecked(i == 0)
            self._filters.addButton(tab, i)
            filters.addWidget(tab)
        filters.addStretch(1)
        column.addLayout(filters)
        self.list = SessionList()
        column.addWidget(self.list, 1)
        self.list_message = label("", "muted", wrap=True)
        self.list_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.list_message.setContentsMargins(20, 24, 20, 24)
        self.list_message.hide()
        column.addWidget(self.list_message)
        self.more = button("Mostrar mais", self._show_more, kind="quiet")
        self.more.hide()
        column.addWidget(self.more, alignment=Qt.AlignmentFlag.AlignCenter)
        splitter.addWidget(side)
        self.view = SessionView()
        self.view.setMinimumWidth(380)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 740])
        self._stack.addWidget(splitter)
        self._stack.addWidget(self._empty_page())

    def _empty_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(12)
        layout.addStretch(1)
        self._art = QLabel()
        self._art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._art)
        title = label("Solte um áudio ou vídeo aqui", "title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        text = label("A transcrição é feita neste computador e fica guardada na biblioteca.")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setWordWrap(True)
        layout.addWidget(text)
        layout.addSpacing(8)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addStretch(1)
        actions.addWidget(
            button("Adicionar arquivos", self.add_requested.emit, kind="primary", icon="add")
        )
        actions.addWidget(button("Gravar", self.record_requested.emit, icon="record"))
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(2)
        self._refresh_art()
        theme.changed.connect(self._refresh_art)
        return page

    def _refresh_art(self) -> None:
        image = QPixmap(str(ROOT / "assets" / f"vazio-{'escuro' if theme.dark else 'claro'}.png"))
        self._art.setVisible(not image.isNull())
        if not image.isNull():
            ratio = self.devicePixelRatioF()
            image = image.scaled(
                QSize(420, 280) * ratio,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            image.setDevicePixelRatio(ratio)
            self._art.setPixmap(image)

    def _connect(self) -> None:
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(220)
        self._search_timer.timeout.connect(self._search_changed)
        self.search.textChanged.connect(lambda _: self._search_timer.start())
        self.list.opened.connect(self.open)
        self.list.customContextMenuRequested.connect(self._context_menu)
        view = self.view
        view.build_menu = self._fill_menu
        view.export_requested.connect(self.export_current)
        view.cancel_requested.connect(self.cancel_current)
        view.retry_requested.connect(self.transcribe_again)
        view.editor.reload_requested.connect(self.reload)
        insights = view.insights
        insights.generate_requested.connect(self.semantic.generate_insights)
        insights.cancel_requested.connect(self.semantic.cancel_insights)
        insights.check_db_requested.connect(self.semantic.check_insights)
        self.semantic.insight_progress.connect(insights.apply_progress)
        self.semantic.insights_ready.connect(insights.apply_ready)
        self.semantic.insights_error.connect(self._insights_failed)
        self.semantic.insights_check_result.connect(insights.apply_check_result)

    # ── Lista ─────────────────────────────────────────────────────────────

    def _filter_changed(self) -> None:
        self._limit = PAGE_SIZE
        self.refresh()

    def _search_changed(self) -> None:
        self._limit = PAGE_SIZE
        self.refresh()

    def _show_more(self) -> None:
        self._limit += PAGE_SIZE
        self.refresh()

    def refresh(self) -> None:
        self._request += 1
        request = self._request
        search = self.search.text().strip()
        kind = _FILTERS[self._filters.checkedId()][1]
        limit = self._limit

        def done(data) -> None:
            # Uma busca mais nova pode ter terminado antes.
            if request == self._request:
                self._show_rows(*data, search, kind)

        def failed(exc: BaseException) -> None:
            if request == self._request:
                log.error("library_list_failed", error=str(exc))
                self._list_note(f"Não foi possível abrir a biblioteca. {exc}")

        self.tasks.submit(lambda: _fetch(search, kind, limit), done, failed)

    def _show_rows(self, rows: list[SessionRow], more: bool, search: str, kind) -> None:
        self._loaded = True
        words = fold(search).replace('"', " ").split()
        active = [
            job.row
            for job in self.jobs.values()
            if job.active
            and kind != "realtime"
            and all(word in fold(Path(job.row.title).name) for word in words)
        ]
        ids = {row.source_id for row in active}
        rows = active + [r for r in rows if r.source_type != "batch" or r.source_id not in ids]
        self.list.set_rows(rows, self.key)
        self.more.setVisible(more)
        if not rows and search:
            self._list_note(f"Nada encontrado para “{search}”.")
        elif not rows:
            self._list_note("Nenhuma sessão aqui ainda.")
        else:
            self._list_note("")
        empty = not rows and not search and kind is None
        self._stack.setCurrentIndex(1 if empty else 0)

    def _list_note(self, text: str) -> None:
        self.list_message.setText(text)
        self.list_message.setVisible(bool(text))
        self.list.setVisible(not text or bool(self.list.sessions.rows))

    # ── Abrir ─────────────────────────────────────────────────────────────

    def open(self, key: Key) -> None:
        if key == self._loading or (key == self.key and self._loading is None):
            return
        self._loading = key

        def stay() -> None:
            self._loading = None
            self.list.select(self.key)

        self.view.editor.leave(lambda: self._open(key), stay)

    def _open(self, key: Key) -> None:
        self._loading = None
        self.key = key
        self._stack.setCurrentIndex(0)
        self.list.select(key)
        self.reload()

    def reload(self) -> None:
        key = self.key
        if key is None:
            return
        job = self.jobs.get(key[1]) if key[0] == "batch" else None
        if job and job.active:
            self.view.show_job(job)
            return

        def done(detail) -> None:
            if key == self.key:
                self.view.show_detail(detail, self.search.text().strip().replace('"', ""))

        def failed(exc: BaseException) -> None:
            if key == self.key:
                self.view.show_message(f"Não foi possível abrir a sessão. {exc}")

        self.tasks.submit(lambda: _detail(key), done, failed)

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def find(self) -> None:
        """Ctrl+F: dentro da sessão se o foco estiver nela, senão na biblioteca."""
        focus = QApplication.focusWidget()
        if focus and self.view.isAncestorOf(focus) and self.view.find_button.isEnabled():
            self.view.open_find()
        else:
            self._stack.setCurrentIndex(0)
            self.focus_search()

    @property
    def row(self) -> SessionRow | None:
        """Sessão aberta, mesmo que os detalhes ainda estejam chegando."""
        if self.key is None:
            return None
        if self.view.detail and key_of(self.view.detail.row) == self.key:
            return self.view.detail.row
        return next((r for r in self.list.sessions.rows if key_of(r) == self.key), None)

    # ── Transcrição de arquivos ───────────────────────────────────────────

    def add_files(self, paths: list[str]) -> None:
        params = self._params()
        last = None
        for path in paths:
            job = self.queue.submit(path, params)
            row = SessionRow(
                source_type="batch",
                source_id=job.id,
                title=str(path),
                provider=params.model,
                language=params.language,
                duration_sec=None,
                started_at=datetime.now(UTC).isoformat(),
                finished_at=None,
                status="pending",
            )
            self.jobs[job.id] = LiveJob(row)
            last = last or key_of(row)
            self.activity.emit(f"Na fila: {Path(path).name}")
        # Filtros e buscas antigas esconderiam o arquivo recém-adicionado.
        self._filters.button(0).setChecked(True)
        self.search.clear()
        self.refresh()
        if last:
            self.open(last)

    def on_progress(self, ev: ProgressEvent) -> None:
        if job := self.jobs.get(ev.job_id):
            job.stage, job.progress, job.message = ev.stage, ev.progress, ev.message
            self._job_changed(job)

    def on_segment(self, ev: SegmentEvent) -> None:
        if job := self.jobs.get(ev.job_id):
            job.segments.append(ev)
            if self.key == key_of(job.row) and self.view.detail is None:
                self.view.editor.append_live(ev)

    def on_status(self, ev: JobStatusEvent) -> None:
        job = self.jobs.get(ev.job_id)
        if job is None:
            return
        name = Path(job.row.title).name
        if ev.status == JobStatus.RUNNING:
            if job.status != "cancelling":
                job.status = "running"
            self._job_changed(job)
            self.activity.emit(f"Transcrevendo: {name}")
            return
        job.status = ev.status.value
        job.row = job.row.model_copy(update={"status": ev.status.value, "error": ev.error})
        job.segments = []
        key = key_of(job.row)
        if self.key == key:
            self.reload()
        self.refresh()
        if ev.status == JobStatus.COMPLETED:
            self.activity.emit(f"Concluída: {name}")
            if self.key != key or not self.isVisible():
                self._say(f"{name} está pronto.", action="Abrir", callback=lambda: self.open(key))
            if self.auto_insights():
                self.semantic.generate_insights(ev.job_id, "batch")
        elif ev.status == JobStatus.CANCELLED:
            self.activity.emit(f"Cancelada: {name}")
        else:
            self.activity.emit(f"Falhou: {name}. {ev.error}")
            if self.key != key or not self.isVisible():
                self._say(
                    f"{name} não foi transcrito. {ev.error}",
                    error=True,
                    action="Abrir",
                    callback=lambda: self.open(key),
                )

    def _job_changed(self, job: LiveJob) -> None:
        key = key_of(job.row)
        self.list.sessions.touch(key)
        if self.key == key and self.view.detail is None:
            self.view.update_job(job)

    def cancel_current(self) -> None:
        if self.key and (job := self.jobs.get(self.key[1])):
            self._cancel(job)

    def _cancel(self, job: LiveJob) -> None:
        sid = job.row.source_id
        if self.queue.discard(sid):
            del self.jobs[sid]
            if self.key == key_of(job.row):
                self._close_view()
            self.refresh()
        elif self.queue.cancel(sid):
            job.status = "cancelling"
            self._job_changed(job)

    def transcribe_again(self) -> None:
        row = self.row
        if row is None or row.source_type != "batch":
            return
        if not Path(row.title).is_file():
            self._say(f"O arquivo não está mais em {row.title}.", error=True)
            return
        key = key_of(row)
        if row.status in ("failed", "cancelled"):
            # Não há texto salvo: a tentativa nova substitui a antiga.
            self.tasks.submit(lambda: _delete(key), lambda _: self.refresh(), self._failed)
        self.add_files([row.title])

    # ── Ações da sessão ───────────────────────────────────────────────────

    def _context_menu(self, pos) -> None:
        index = self.list.indexAt(pos)
        if isinstance(row := index.data(ROW), SessionRow):
            self.open(key_of(row))
            menu = QMenu(self)
            self._fill_menu(menu, row)
            menu.exec(self.list.viewport().mapToGlobal(pos))
            menu.deleteLater()

    def _fill_menu(self, menu: QMenu, row: SessionRow | None = None) -> None:
        row = row or self.row
        if row is None:
            return

        def add(text: str, slot, icon: str, *, enabled: bool = True) -> None:
            action = menu.addAction(theme.icon(icon), text)
            action.triggered.connect(lambda _=False: slot())
            action.setEnabled(enabled)

        batch = row.source_type == "batch"
        job = self.jobs.get(row.source_id) if batch else None
        if job and job.active:
            add("Cancelar", lambda: self._cancel(job), "close", enabled=job.status != "cancelling")
            return
        detail = self.view.detail
        if detail and key_of(detail.row) != key_of(row):
            detail = None
        editor = self.view.editor
        ended = row.status in ("completed", "finished", "partial", "failed")
        has_text = ended and (detail is None or bool(detail.segments))
        add("Exportar…", self.export_current, "export", enabled=has_text)
        add("Copiar texto", self.copy_current, "copy", enabled=has_text and detail is not None)
        if detail and has_text:
            add("Nomear falante…", editor.rename_speaker, "person")
        if batch:
            menu.addSeparator()
            add("Transcrever de novo", self.transcribe_again, "retry")
            add("Abrir pasta do arquivo", self._open_folder, "folder")
        if detail and ended and detail.audio_count:
            menu.addSeparator()
            add(
                "Retirar proteção do áudio" if detail.protected else "Proteger áudio",
                lambda: self.change_audio(remove=False),
                "shield",
            )
            add("Excluir áudio…", lambda: self.change_audio(remove=True), "trash")
        menu.addSeparator()
        add("Excluir sessão…", self.delete_current, "trash", enabled=row.status != "running")

    def copy_current(self) -> None:
        self.view.editor.copy_text()
        self._say("Texto copiado.")

    def _open_folder(self) -> None:
        if self.row:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.row.title).parent)))

    def export_current(self) -> None:
        row = self.row
        job = self.jobs.get(row.source_id) if row else None
        if row is None or (job and job.active) or row.status in ("cancelled", "running"):
            self._say("Abra uma sessão concluída para exportar.")
            return
        # O arquivo exportado precisa incluir a última edição.
        self.view.editor.leave(lambda: self._export(row))

    def _export(self, row: SessionRow) -> None:
        dialog = ExportDialog(row, self)
        accepted = dialog.exec() == ExportDialog.DialogCode.Accepted
        dialog.deleteLater()
        if accepted:
            folder = str(dialog.saved[0].parent)
            n = len(dialog.saved)
            self._say(
                f"{n} arquivos salvos em {folder}" if n > 1 else f"Salvo em {dialog.saved[0]}",
                action="Abrir pasta",
                callback=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)),
            )
            self.activity.emit(f"Exportação salva em {folder}")

    def change_audio(self, *, remove: bool) -> None:
        detail = self.view.detail
        if not detail or not detail.audio_count:
            return
        if remove and not self._confirm(
            "Excluir áudio",
            "Excluir o áudio desta sessão? O texto, as versões e as análises serão mantidos.",
        ):
            return
        key = key_of(detail.row)
        if self.view.editor.player:
            self.view.editor.player.pause()

        def done(pending: int) -> None:
            self._warn_pending(pending)
            if self.key == key:
                self.view.editor.leave(self.reload)

        self.tasks.submit(
            lambda: _change_audio(key[1], remove=remove, protect=not detail.protected),
            done,
            self._failed,
        )

    def delete_current(self) -> None:
        row = self.row
        if row is None:
            return
        name = formatting.session_title(row.source_type, row.title, row.started_at)
        if not self._confirm(
            "Excluir sessão",
            f"Excluir “{name}”?\n\nO texto, as versões, os insights e as gravações da "
            "biblioteca serão apagados, inclusive os protegidos. O arquivo importado e as "
            "exportações serão mantidos. Não é possível desfazer.",
        ):
            return
        key = key_of(row)
        self.semantic.cancel_insights(row.source_id, row.source_type)
        # Só a sessão excluída sai da tela. Outra pode ter sido aberta nesse meio-tempo.
        if self.key == key:
            self._close_view()

        def done(pending: int) -> None:
            self.jobs.pop(key[1], None)
            self.refresh()
            self._warn_pending(pending)

        self.tasks.submit(lambda: _delete(key), done, self._failed)

    def _close_view(self) -> None:
        self.key = None
        self.view.show_message("Escolha uma sessão na lista.")

    # ── Mensagens ─────────────────────────────────────────────────────────

    def _confirm(self, title: str, text: str) -> bool:
        yes = QMessageBox.StandardButton.Yes
        cancel = QMessageBox.StandardButton.Cancel
        return QMessageBox.question(self, title, text, yes | cancel, cancel) == yes

    def _say(self, text: str, *, error=False, action="", callback=None) -> None:
        self.notify.emit(text, error, action, callback)

    def _failed(self, exc: BaseException) -> None:
        log.error("library_action_failed", error=str(exc))
        self._say(str(exc), error=True)
        self.refresh()

    def _warn_pending(self, pending: int) -> None:
        if pending:
            self._say(
                formatting.plural(pending, "áudio não pôde", "áudios não puderam")
                + " sair do disco agora. Confira a pasta em Ajustes, Gravações e revisões.",
                error=True,
            )

    def _insights_failed(self, session_id: str, message: str, source_type: str) -> None:
        self.view.insights.apply_error(session_id, message, source_type)
        if self.key != (source_type, session_id) and message != "Geração cancelada.":
            self._say(f"Os insights não foram gerados. {message}", error=True)

    def shutdown(self) -> None:
        if self.view.editor.player:
            self.view.editor.player.pause()
        self._search_timer.stop()
        self.tasks.abandon()
        self.semantic.stop()
