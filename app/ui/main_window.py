"""Janela principal: navegação, atalhos, arquivos soltos e encerramento."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.core.config import get_settings
from app.core.events import JobStatus, ProgressEvent
from app.core.logging import get_logger
from app.core.runtime import RuntimeInfo, probe_runtime
from app.ffmpeg import install_hint
from app.ui.formatting import plural
from app.ui.pages.library import LibraryPage
from app.ui.pages.record import RecordPage
from app.ui.pages.settings import SettingsPage
from app.ui.store import Store
from app.ui.theme import app_icon, theme
from app.ui.widgets.controls import button, label, open_menu
from app.ui.widgets.notice import Notice
from app.workers.job_queue import JobQueue
from app.workers.qt_worker import start_worker_thread

log = get_logger(__name__)

MEDIA_FILTER = (
    "Áudio e vídeo (*.mp3 *.wav *.m4a *.flac *.ogg *.opus *.aac *.wma "
    "*.mp4 *.mkv *.mov *.avi *.webm *.ts);;Todos os arquivos (*)"
)
MANUAL_URL = "https://github.com/ddcsilva/transcreve-ai/blob/master/MANUAL.md"
LIBRARY, RECORD, SETTINGS = range(3)


class _RuntimeProbe(QObject):
    done = Signal(object)  # RuntimeInfo

    @Slot()
    def run(self) -> None:
        self.done.emit(probe_runtime())


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = get_settings()
        self.store = Store(self)
        theme.install(self.store.get("theme"))
        self.setWindowTitle("TranscreveAI")
        self.setWindowIcon(app_icon())
        self.resize(1200, 800)
        self.setMinimumSize(900, 600)
        self.setAcceptDrops(True)

        # Desconhecido até a sondagem terminar, para não bloquear a abertura.
        self.runtime: RuntimeInfo | None = None
        self._waiting_files: list[str] = []
        self._closing = False
        self._close_after_capture = False

        self.queue = JobQueue()
        self.worker_thread, self.worker = start_worker_thread(self.queue)
        self._build_ui()
        self._build_actions()
        self._connect()
        self._probe_thread: QThread | None = None
        self.probe_runtime()

    # ── Construção ────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.library = LibraryPage(self.queue, lambda: self.store.params(self.runtime))
        self.record = RecordPage(self.store)
        self.preferences = SettingsPage(self.store)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(176)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(12, 18, 12, 14)
        side.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(6, 0, 0, 14)
        brand.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(app_icon().pixmap(QSize(28, 28), self.devicePixelRatioF()))
        brand.addWidget(mark)
        brand.addWidget(label("TranscreveAI", "brand"))
        brand.addStretch(1)
        side.addLayout(brand)
        self.nav = {}
        for page, title, icon in (
            (LIBRARY, "Biblioteca", "library"),
            (RECORD, "Gravar", "record"),
            (SETTINGS, "Ajustes", "settings"),
        ):
            if page == SETTINGS:
                side.addStretch(1)
            item = button(title, lambda p=page: self.show_page(p), kind="nav", icon=icon)
            item.setCheckable(True)
            item.setAutoExclusive(True)
            self.nav[page] = item
            side.addWidget(item)
        self.more = button("Mais", kind="nav", icon="more")
        side.addWidget(self.more)
        layout.addWidget(sidebar)

        content = QVBoxLayout()
        content.setSpacing(0)
        self.notice = Notice()
        holder = QHBoxLayout()
        holder.setContentsMargins(16, 0, 16, 0)
        holder.addWidget(self.notice)
        content.addLayout(holder)
        self.pages = QStackedWidget()
        for page in (self.library, self.record, self.preferences):
            self.pages.addWidget(page)
        content.addWidget(self.pages, 1)
        layout.addLayout(content, 1)
        self.show_page(LIBRARY)
        self.library.list.setFocus()

        self._drop = QLabel("Solte para transcrever", self)
        self._drop.setObjectName("drop")
        self._drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._drop.hide()

    def _build_actions(self) -> None:
        menu = QMenu(self)
        self._menu_icons: list[tuple[QAction, str]] = []

        def add(text: str, slot, icon: str = "", shortcut: str = "", *, visible: bool = True):
            action = QAction(text, self)
            action.triggered.connect(lambda _=False: slot())
            if shortcut:
                action.setShortcut(shortcut)
            if icon:
                self._menu_icons.append((action, icon))
            self.addAction(action)
            if visible:
                menu.addAction(action)

        add("Adicionar arquivos…", self.choose_files, "add", "Ctrl+O")
        add("Exportar sessão…", self._export, "export", "Ctrl+E")
        add("Abrir pasta de exportações", self._open_exports, "folder")
        menu.addSeparator()
        add("Manual", self._open_manual, "book")
        add("Sobre", self._about, "info")
        menu.addSeparator()
        add("Sair", self.close, "exit", "Ctrl+Q")
        add("Buscar", self._find, shortcut="Ctrl+F", visible=False)
        add("Salvar edição", self.library.view.editor.save, shortcut="Ctrl+S", visible=False)
        self.more.clicked.connect(lambda _=False: open_menu(self.more, menu))
        self._refresh_menu_icons()
        theme.changed.connect(self._refresh_menu_icons)

    def _refresh_menu_icons(self) -> None:
        for action, icon in self._menu_icons:
            action.setIcon(theme.icon(icon))

    def _connect(self) -> None:
        library, record = self.library, self.record
        self.worker.progress.connect(library.on_progress)
        self.worker.progress.connect(self._watch_diarization)
        self.worker.segment.connect(library.on_segment)
        self.worker.status_changed.connect(library.on_status)
        library.auto_insights = lambda: self.store.get("auto_insights")
        library.add_requested.connect(self.choose_files)
        library.record_requested.connect(lambda: self.show_page(RECORD))
        for page in (library, record):
            page.notify.connect(self.say)
            page.activity.connect(self.preferences.log)
        record.finished.connect(self._captured)
        record.state_changed.connect(self._capture_state)
        self.preferences.insights_changed.connect(library.view.insights.update_destination)
        self.preferences.library.maintained.connect(library.refresh)
        self._capture_clock = QTimer(self)
        self._capture_clock.setInterval(500)
        self._capture_clock.timeout.connect(self._show_capture_time)

    # ── Navegação e avisos ────────────────────────────────────────────────

    def show_page(self, page: int) -> None:
        self.nav[page].setChecked(True)
        self.pages.setCurrentIndex(page)

    def say(self, text: str, error: bool = False, action: str = "", callback=None) -> None:
        def run() -> None:
            self.show_page(LIBRARY)
            callback()

        self.notice.show_message(
            text, error=error, action=action, callback=run if callback else None
        )

    def _find(self) -> None:
        self.show_page(LIBRARY)
        self.library.find()

    def _export(self) -> None:
        self.show_page(LIBRARY)
        self.library.export_current()

    # ── Ambiente ──────────────────────────────────────────────────────────

    def probe_runtime(self) -> None:
        if self._probe_thread is not None and self._probe_thread.isRunning():
            return
        thread = QThread(self)
        probe = _RuntimeProbe()
        probe.moveToThread(thread)
        thread.started.connect(probe.run)
        probe.done.connect(self._runtime_ready)
        probe.done.connect(thread.quit)
        self._probe_thread, self._probe = thread, probe
        thread.start()

    @Slot(object)
    def _runtime_ready(self, runtime: RuntimeInfo) -> None:
        self.runtime = runtime
        self.record.set_runtime(runtime)
        self.preferences.set_runtime(runtime)
        waiting, self._waiting_files = self._waiting_files, []
        if not runtime.ffmpeg_available:
            self._missing_ffmpeg()
        elif waiting:
            self.add_files(waiting)

    def _missing_ffmpeg(self) -> None:
        self.notice.show_message(
            f"Falta o FFmpeg, usado para ler áudio e vídeo. {install_hint()}",
            error=True,
            action="Verificar de novo",
            callback=self.probe_runtime,
        )

    # ── Arquivos ──────────────────────────────────────────────────────────

    def choose_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Adicionar arquivos", "", MEDIA_FILTER)
        if paths:
            self.add_files(paths)

    def add_files(self, paths: list[str]) -> None:
        self.show_page(LIBRARY)
        if self.runtime is None:
            # A sondagem leva menos de um segundo. Os arquivos entram na fila em seguida.
            self._waiting_files += paths
        elif not self.runtime.ffmpeg_available:
            self._missing_ffmpeg()
        else:
            self.library.add_files(paths)

    @staticmethod
    def _local_files(mime) -> list[str]:
        paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
        return [path for path in paths if Path(path).is_file()]

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._local_files(event.mimeData()):
            event.acceptProposedAction()
            self._drop.setGeometry(self.rect().adjusted(20, 20, -20, -20))
            self._drop.raise_()
            self._drop.show()

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._drop.hide()

    def dropEvent(self, event) -> None:  # noqa: N802
        self._drop.hide()
        if paths := self._local_files(event.mimeData()):
            event.acceptProposedAction()
            self.add_files(paths)

    def _watch_diarization(self, ev: ProgressEvent) -> None:
        if ev.stage == "diarizing" and ev.message.startswith("Diarização indisponível"):
            self.preferences.log(ev.message)
            self.say(ev.message, True)

    # ── Gravação ──────────────────────────────────────────────────────────

    def _capture_state(self, state: str) -> None:
        if state == "running":
            theme.set_icon(self.nav[RECORD], "record", "record")
            self._capture_clock.start()
            self._show_capture_time()
            if self._close_after_capture:
                self.record.stop()
        elif state == "idle":
            theme.set_icon(self.nav[RECORD], "record")
            self._capture_clock.stop()
            self.nav[RECORD].setText("Gravar")
            if self._close_after_capture:
                QTimer.singleShot(0, self.close)

    def _show_capture_time(self) -> None:
        self.nav[RECORD].setText(f"Gravar  {self.record.elapsed.text()}")

    def _captured(self, session_id: str) -> None:
        self.library.refresh()
        self.library.open(("realtime", session_id))
        if self.pages.currentIndex() == RECORD:
            self.show_page(LIBRARY)

    # ── Menu ──────────────────────────────────────────────────────────────

    def _open_exports(self) -> None:
        self.settings.exports_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.settings.exports_dir)))

    @staticmethod
    def _open_manual() -> None:
        manual = Path(__file__).parents[2] / "MANUAL.md"
        url = QUrl.fromLocalFile(str(manual)) if manual.exists() else QUrl(MANUAL_URL)
        QDesktopServices.openUrl(url)

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "Sobre o TranscreveAI",
            f"<h3>TranscreveAI {__version__}</h3>"
            "<p>Transcreve áudio e vídeo no seu computador. Serviços na nuvem só funcionam "
            "com a sua autorização.</p>"
            "<p>Feito com Whisper, FFmpeg, Qt e a fonte Atkinson Hyperlegible Next.</p>",
        )

    # ── Encerramento ──────────────────────────────────────────────────────

    def _confirm_close(self) -> bool:
        active = sum(j.status in (JobStatus.PENDING, JobStatus.RUNNING) for j in self.queue.all())
        if not active:
            return True
        yes = QMessageBox.StandardButton.Yes
        no = QMessageBox.StandardButton.No
        count = plural(active, "transcrição não terminou", "transcrições não terminaram")
        return (
            QMessageBox.question(
                self,
                "Sair do TranscreveAI",
                f"{count}. Sair agora descarta o que falta. Sair mesmo assim?",
                yes | no,
                no,
            )
            == yes
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._closing:
            if not self._confirm_close():
                event.ignore()
                return
            if self.library.view.editor.busy():
                event.ignore()
                self.library.view.editor.leave(self.close)
                return
        self._closing = True
        if self.record.state != "idle":
            event.ignore()
            if not self._close_after_capture:
                self._close_after_capture = True
                self.record.stop()
            return
        for job in self.queue.all():
            self.queue.cancel(job.id)
        self.worker.stop()
        self.queue.close()
        self.worker_thread.quit()
        self._probe_thread.quit()
        if self.worker_thread.isRunning() or self._probe_thread.isRunning():
            # A chamada nativa em andamento termina sozinha. Interrompê-la corromperia a memória.
            self.setEnabled(False)
            self.notice.show_message("Encerrando as tarefas…", error=True)
            event.ignore()
            QTimer.singleShot(150, self.close)
            return
        self.library.shutdown()
        super().closeEvent(event)
