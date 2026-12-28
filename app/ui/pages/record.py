"""Gravar: transcrição ao vivo do microfone, do som do computador ou dos dois."""

from __future__ import annotations

from time import monotonic

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor, QTextOption
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.events import SegmentEvent
from app.core.logging import get_logger
from app.core.runtime import RuntimeInfo
from app.database.connection import get_connection
from app.database.realtime_repo import RealtimeRepository
from app.providers.base import ProviderError
from app.realtime.capture import list_loopback_devices, list_microphones, probe_levels
from app.realtime.realtime_pipeline import RealtimePipeline
from app.settings.profiles import Profile, all_profiles, get_profile
from app.ui.formatting import LANGUAGES, duration
from app.ui.store import Store
from app.ui.tasks import Tasks
from app.ui.theme import theme
from app.ui.widgets.controls import ComboBox, Expander, Meter, button, label, set_role

log = get_logger(__name__)

SOURCES = [
    ("mic", "Microfone", "mic"),
    ("loopback", "Som do computador", "system"),
    ("mix", "Os dois", "both"),
]

_GUTTER = 64  # largura da margem dos horários no texto ao vivo


class RecordPage(QWidget):
    notify = Signal(str, bool, str, object)
    finished = Signal(str)  # session_id
    state_changed = Signal(str)
    activity = Signal(str)
    # Emitido pela thread do reconhecimento e entregue na thread da tela.
    _segment = Signal(object)

    def __init__(self, store: Store) -> None:
        super().__init__()
        self.store = store
        self.state = "idle"
        self.runtime: RuntimeInfo | None = None
        self.pipeline: RealtimePipeline | None = None
        self.tasks = Tasks(self)
        self._conn = None
        self._began = 0.0
        self._blocks: dict[int, int] = {}
        self._segment.connect(self._show_segment)
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._tick)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._stack = QStackedWidget()
        self._stack.addWidget(self._setup_page())
        self._stack.addWidget(self._live_page())
        layout.addWidget(self._stack)
        self._source_changed()
        self._profile_changed()
        self._feedback("")
        self._controls("idle")
        store.changed.connect(self._store_changed)

    # ── Construção ────────────────────────────────────────────────────────

    def _setup_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        outer = QHBoxLayout(page)
        outer.setContentsMargins(32, 28, 32, 28)
        column = QWidget()
        column.setMaximumWidth(660)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        outer.addWidget(column, 1)
        outer.addStretch(0)

        layout.addWidget(label("Gravar", "title"))
        layout.addWidget(
            label("A fala vira texto enquanto a conversa acontece.", "muted", wrap=True)
        )
        layout.addSpacing(4)
        choices = QHBoxLayout()
        choices.setSpacing(10)
        self.sources = QButtonGroup(self)
        self.source_buttons = {}
        for i, (code, title, icon) in enumerate(SOURCES):
            choice = button(title, kind="choice", icon=icon)
            choice.setIconSize(QSize(22, 22))
            choice.setCheckable(True)
            self.sources.addButton(choice, i)
            self.source_buttons[code] = choice
            choices.addWidget(choice, 1)
        self.source_buttons[self.store.get("source")].setChecked(True)
        self.sources.idClicked.connect(lambda _: self._source_changed())
        layout.addLayout(choices)
        self.source_note = label("", "small", wrap=True)
        layout.addWidget(self.source_note)
        self.record_audio = QCheckBox("Guardar também o áudio")
        self.record_audio.setToolTip("Permite ouvir a conversa depois, junto com o texto.")
        group = QVBoxLayout()
        group.setSpacing(2)
        group.addWidget(self.record_audio)
        self.record_note = label("", "small", wrap=True)
        self.record_note.setContentsMargins(28, 0, 0, 0)
        group.addWidget(self.record_note)
        layout.addLayout(group)
        layout.addSpacing(6)
        self.start_button = button("Começar", self.start, kind="record", icon="record")
        layout.addWidget(self.start_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.feedback = label("", "muted", wrap=True)
        layout.addWidget(self.feedback)
        layout.addWidget(
            label("Avise os participantes e só grave com a autorização deles.", "small", wrap=True)
        )
        layout.addSpacing(6)

        options = Expander("Mais opções")
        form = QFormLayout(options.body)
        form.setContentsMargins(4, 4, 0, 0)
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(20)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.profile = ComboBox()
        for cfg in all_profiles():
            self.profile.addItem(cfg.label, cfg.profile.value)
        self.profile.select(self.store.get("default_profile"))
        self.profile.currentIndexChanged.connect(lambda _: self._profile_changed())
        form.addRow("Perfil", self.profile)
        self.profile_note = label("", "small", wrap=True)
        form.addRow("", self.profile_note)
        self.device = ComboBox()
        self.device.addItem("Padrão do sistema", None)
        for mic in list_microphones():
            self.device.addItem(mic.name, mic.index)
        form.addRow("Microfone", self.device)
        self.language = ComboBox()
        self.language.addItem("Detectar", "")
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.select(self.store.get("language"))
        self.language.currentIndexChanged.connect(
            lambda _: self.store.set("language", self.language.currentData())
        )
        form.addRow("Idioma", self.language)
        self.probe_button = button("Testar por 3 segundos", self.probe)
        line = QHBoxLayout()
        line.addWidget(self.probe_button)
        line.addStretch(1)
        form.addRow("Níveis", line)
        self._probe_meters = {
            "mic": Meter("Microfone"),
            "loopback": Meter("Computador"),
        }
        for meter in self._probe_meters.values():
            form.addRow("", meter)
        layout.addWidget(options)
        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _live_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 24, 28, 16)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(16)
        self.elapsed = label("0:00", "title")
        top.addWidget(self.elapsed)
        self.live_status = label("", "muted", wrap=True)
        top.addWidget(self.live_status, 1)
        self.stop_button = button("Parar", self.stop, kind="record", icon="stop")
        top.addWidget(self.stop_button)
        layout.addLayout(top)
        self._meters = {"mic": Meter("Microfone"), "loopback": Meter("Computador")}
        for meter in self._meters.values():
            layout.addWidget(meter)
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setProperty("role", "reading")
        self.text.setPlaceholderText("As falas aparecem aqui.")
        self.text.setAccessibleName("Texto ao vivo")
        layout.addWidget(self.text, 1)
        return page

    # ── Opções ────────────────────────────────────────────────────────────

    @property
    def source(self) -> str:
        return SOURCES[self.sources.checkedId()][0]

    def _source_changed(self) -> None:
        source = self.source
        self.store.set("source", source)
        note = ""
        if source != "mic":
            note = "O som do computador inclui outros aplicativos e notificações. Use fones."
            if not list_loopback_devices():
                note = (
                    "Não foi encontrada uma saída de áudio para capturar. "
                    "Confira o dispositivo ou instale o complemento loopback."
                )
        self.source_note.setText(note)
        self.source_note.setVisible(bool(note))
        self.device.setEnabled(source != "loopback")
        for name, meter in self._probe_meters.items():
            meter.setVisible(source in (name, "mix"))
            meter.set_value(0)
        for name, meter in self._meters.items():
            meter.setVisible(source in (name, "mix"))

    def _profile_changed(self) -> None:
        code = self.profile.currentData()
        self.store.set("default_profile", code)
        cfg = get_profile(code)
        note = cfg.description
        settings = self.store.settings
        if cfg.allow_cloud and not settings.deepgram_api_key:
            note += " Falta a chave DEEPGRAM_API_KEY no arquivo .env."
        elif cfg.allow_cloud and not settings.allow_cloud:
            note += " A nuvem está bloqueada. Defina TRANSCREVEAI_ALLOW_CLOUD=true no .env."
        self.profile_note.setText(note)
        # Combinar fontes e gravar só existem no reconhecimento local.
        self.source_buttons["mix"].setEnabled(not cfg.allow_cloud)
        self.record_audio.setEnabled(not cfg.allow_cloud)
        self.record_note.setText(
            "Este perfil envia o áudio para a nuvem e não guarda gravação."
            if cfg.allow_cloud
            else "Sem isso, só o texto é salvo."
        )
        if cfg.allow_cloud:
            self.record_audio.setChecked(False)
            if self.source == "mix":
                self.source_buttons["mic"].setChecked(True)
                self._source_changed()

    def _store_changed(self, name: str) -> None:
        if name == "language":
            self.language.select(self.store.get("language"))
        elif name == "default_profile" and self.state == "idle":
            self.profile.select(self.store.get("default_profile"))

    def set_runtime(self, runtime: RuntimeInfo) -> None:
        self.runtime = runtime
        self._controls(self.state)

    # ── Estados ───────────────────────────────────────────────────────────

    def _controls(self, state: str) -> None:
        self.state = state
        idle = state == "idle"
        # Sem a detecção da GPU, a primeira captura começaria na CPU.
        self.start_button.setEnabled(idle and self.runtime is not None)
        self.probe_button.setEnabled(idle)
        self.profile.setEnabled(idle)
        for choice in self.source_buttons.values():
            choice.setEnabled(idle)
        if idle:
            self._profile_changed()
        self.stop_button.setEnabled(state == "running")
        self._stack.setCurrentIndex(1 if state in ("starting", "running", "stopping") else 0)
        self.state_changed.emit(state)

    def _say(self, text: str, error: bool = False) -> None:
        self.notify.emit(text, error, "", None)

    def _feedback(self, text: str, *, error: bool = False) -> None:
        set_role(self.feedback, "role", "error" if error else "muted")
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def probe(self) -> None:
        source, device = self.source, self.device.currentData()
        self._controls("probe")
        self.probe_button.setText("Ouvindo…")

        def finish() -> None:
            self.probe_button.setText("Testar por 3 segundos")
            self._controls("idle")

        def done(levels: dict[str, float]) -> None:
            finish()
            for name, level in levels.items():
                self._probe_meters[name].set_value(level)
            silent = [self._probe_meters[k].accessibleName() for k, v in levels.items() if v < 0.01]
            self._feedback(
                f"Nenhum som em: {', '.join(silent)}." if silent else "", error=bool(silent)
            )

        def failed(exc: BaseException) -> None:
            finish()
            self._feedback(f"Não foi possível medir o áudio. {exc}", error=True)

        self.tasks.submit(lambda: probe_levels(source, device), done, failed)

    def _authorized(self, cfg, record: bool) -> bool:
        yes = QMessageBox.StandardButton.Yes
        cancel = QMessageBox.StandardButton.Cancel
        if cfg.allow_cloud and (
            QMessageBox.question(
                self,
                "Enviar áudio para a nuvem",
                "Este perfil envia o áudio desta conversa ao Deepgram. Continuar?",
                yes | cancel,
                cancel,
            )
            != yes
        ):
            return False
        return not record or (
            QMessageBox.question(
                self,
                "Guardar o áudio",
                f"O áudio de “{self.source_buttons[self.source].text()}” será salvo na "
                "biblioteca. O som do computador pode incluir outros aplicativos. "
                "Todos os participantes autorizaram a gravação?",
                yes | cancel,
                cancel,
            )
            == yes
        )

    def start(self) -> None:
        if self.state != "idle" or self.runtime is None:
            return
        self._feedback("")
        source = self.source
        code = self.profile.currentData()
        record = self.record_audio.isChecked()
        try:
            cfg = get_profile(code)
            if cfg.allow_cloud and not self.store.settings.allow_cloud:
                raise ProviderError(
                    "Para enviar áudio ao Deepgram, defina TRANSCREVEAI_ALLOW_CLOUD=true no .env."
                )
            if not self._authorized(cfg, record):
                return
            self._conn = get_connection()
            self.pipeline = RealtimePipeline(
                params=self.store.params(self.runtime),
                on_segment=self._segment.emit,
                source=source,
                device=self.device.currentData() if source != "loopback" else None,
                profile=Profile(code),
                repository=RealtimeRepository(self._conn),
                record=record,
            )
        except Exception as exc:  # noqa: BLE001
            self._failed(exc)
            return
        self.text.clear()
        self._blocks = {}
        for meter in self._meters.values():
            meter.set_value(0)
        self.elapsed.setText("0:00")
        self._live("Preparando. O primeiro uso de um modelo pode incluir o download dele.")
        self._controls("starting")
        self.tasks.submit(self.pipeline.start, lambda _: self._started(), self._failed)

    def _live(self, text: str, *, error: bool = False) -> None:
        set_role(self.live_status, "role", "error" if error else "muted")
        self.live_status.setText(text)

    def _started(self) -> None:
        # A autorização vale para uma captura. A próxima pergunta de novo.
        self.record_audio.setChecked(False)
        self._began = monotonic()
        self._controls("running")
        self._timer.start()
        self._tick()
        self.activity.emit("Captura iniciada")

    def _tick(self) -> None:
        pipeline = self.pipeline
        if not pipeline or not pipeline.router:
            return
        self.elapsed.setText(duration(monotonic() - self._began))
        for name, level in pipeline.router.levels.items():
            self._meters[name].set_value(level)
        if pipeline.incomplete:
            self._live(pipeline.problem or "Alguns trechos se perderam.", error=True)
        else:
            self._live("Gravando áudio e texto" if pipeline.record else "Transcrevendo")

    def stop(self) -> None:
        if self.state != "running":
            return
        self._timer.stop()
        self._live("Finalizando as últimas falas…")
        self._controls("stopping")
        self.tasks.submit(self.pipeline.stop, self._stopped, self._failed)

    def _release(self) -> None:
        self._timer.stop()
        if self._conn is not None:
            self._conn.close()
            self._conn = None
        self.pipeline = None

    def _stopped(self, status: str) -> None:
        session_id = self.pipeline.session_id
        problem = self.pipeline.problem
        self._release()
        if status == "finished":
            self.activity.emit("Captura encerrada")
        else:
            self.activity.emit(f"Captura incompleta. {problem}".strip())
            self._say(f"A sessão ficou incompleta. {problem}".strip(), True)
        self.finished.emit(session_id)
        self._controls("idle")

    def _failed(self, exc: BaseException) -> None:
        log.error("capture_failed", error=str(exc))
        self._release()
        self._feedback(f"Não foi possível gravar. {exc}", error=True)
        self.activity.emit(f"Falha na captura. {exc}")
        self._controls("idle")

    # ── Texto ao vivo ─────────────────────────────────────────────────────

    def _show_segment(self, ev: SegmentEvent) -> None:
        """Cada fala ocupa um parágrafo, reescrito enquanto o reconhecimento a corrige."""
        if not self.pipeline or ev.job_id != self.pipeline.session_id:
            return
        bar = self.text.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 4
        document = self.text.document()
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        if ev.index in self._blocks:
            cursor.setPosition(document.findBlockByNumber(self._blocks[ev.index]).position())
            cursor.movePosition(
                QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor
            )
            cursor.removeSelectedText()
        else:
            cursor.movePosition(QTextCursor.MoveOperation.End)
            if self._blocks:
                cursor.insertBlock()
            self._blocks[ev.index] = cursor.blockNumber()
        # O horário fica na margem e as linhas seguintes se alinham ao texto.
        paragraph = QTextBlockFormat()
        paragraph.setLeftMargin(_GUTTER)
        paragraph.setTextIndent(-_GUTTER)
        paragraph.setBottomMargin(12)
        paragraph.setTabPositions([QTextOption.Tab(_GUTTER, QTextOption.TabType.LeftTab)])
        cursor.setBlockFormat(paragraph)
        quiet, normal = QTextCharFormat(), QTextCharFormat()
        quiet.setForeground(theme.color("muted"))
        normal.setForeground(theme.color("text"))
        cursor.insertText(f"{duration(ev.start)}\t", quiet)
        cursor.insertText(" ".join(ev.text.split()), quiet if ev.is_partial else normal)
        cursor.endEditBlock()
        if follow:
            bar.setValue(bar.maximum())
