"""Editor modal de uma sessão encerrada. A versão muda somente após confirmação do banco."""

from __future__ import annotations

import unicodedata
from contextlib import closing
from difflib import unified_diff
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.database.library import Preferences, media_paths
from app.database.session_service import SessionService
from app.realtime.playback import Player
from app.ui.tasks import Tasks


def _fold(text):
    return "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c)
    )


def _stamp(t):
    minutes, seconds = divmod(int(t), 60)
    return f"{minutes:02}:{seconds:02}"


def _button(title, slot, layout):
    btn = QPushButton(title)
    btn.setAutoDefault(False)
    btn.clicked.connect(slot)
    layout.addWidget(btn)
    return btn


def _write(key, pending, expected, restore):
    with closing(SessionService()) as svc:
        limit = Preferences.load(svc._conn).revisions
        number = svc.save_edits(*key, pending, expected, limit, restore=restore)
        return (
            number,
            svc.versions(*key),
            svc.get_session_detail(*key) if restore is not None else None,
        )


class ReviewDialog(QDialog):
    def __init__(self, detail, query="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Revisar transcrição · TranscreveAI")
        self.resize(980, 595)
        self.tasks = Tasks(self)
        self.key = (detail.row.source_type, detail.row.source_id)
        self.pending = {}
        self.saving = False
        self.closing = False
        self.player = None
        self.version = detail.revision
        self.autosave = QTimer(self)
        self.autosave.setSingleShot(True)
        self.autosave.setInterval(900)
        self.autosave.timeout.connect(self.save)
        layout = QVBoxLayout(self)
        title = QHBoxLayout()
        heading = QLabel("Revisar transcrição")
        heading.setObjectName("reviewHeading")
        title.addWidget(heading)
        title.addStretch()
        self.status = QLabel()
        self.status.setObjectName("saved")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        title.addWidget(self.status)
        layout.addLayout(title)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.find = QLineEdit(query)
        self.find.setPlaceholderText("Localizar fala ou nome…")
        bar.addWidget(self.find)
        self.find.returnPressed.connect(self.locate)
        _button("Próxima", self.locate, bar)
        _button("Renomear falante…", self.rename, bar)
        _button("Copiar texto", self.copy_text, bar)
        self.table = QTableWidget(0, 3)
        self.table.verticalHeader().setMinimumSectionSize(38)
        self.table.setHorizontalHeaderLabels(
            ["Início", "Falante", "Transcrição · duplo clique para editar"]
        )
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setColumnWidth(0, 78)
        self.table.setColumnWidth(1, 138)
        self.table.setWordWrap(True)
        layout.addWidget(self.table)
        self.table.itemChanged.connect(self.edit)
        self.table.cellClicked.connect(self.listen)
        self.fill(detail)
        self.transport = QHBoxLayout()
        layout.addLayout(self.transport)
        self.play_button = _button("▶ Ouvir", self.toggle, self.transport)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(
            0,
            int(
                1000
                * max(detail.row.duration_sec or 0, max((s.end_sec for s in self.segs), default=0))
            ),
        )
        self.seek.setAccessibleName("Posição da reprodução")
        self.seek.sliderReleased.connect(self.jump)
        self.seek.actionTriggered.connect(self.seek_action)
        self.transport.addWidget(self.seek)
        self.clock = QLabel("00:00 / " + _stamp(self.seek.maximum() / 1000))
        self.transport.addWidget(self.clock)
        self.audio_info = QLabel("Verificando áudio…")
        layout.addWidget(self.audio_info)
        self.levels = QHBoxLayout()
        layout.addLayout(self.levels)
        self.play_button.setEnabled(False)
        self.seek.setEnabled(False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(80)
        history = QHBoxLayout()
        layout.addLayout(history)
        self.versions = QComboBox()
        self.versions.setMinimumWidth(255)
        self.versions.setAccessibleName("Versão para comparar ou restaurar")
        history.addWidget(self.versions)
        self.compare_button = _button("Comparar", self.compare, history)
        self.restore_button = _button("Restaurar", self.restore, history)
        history.addStretch(1)
        _button("Salvar", self.save, history)
        _button("Concluir revisão", self.reject, history).setObjectName("primary")
        self.announce_saved()
        if query:
            self.locate()
        self.tasks.submit(self.load, self.ready, lambda exc: self.audio_info.setText(str(exc)))

    def load(self):
        with closing(SessionService()) as svc:
            versions = svc.versions(*self.key)
            if self.key[0] == "batch":
                path = Path(self.detail.row.title)
                paths = {"file": path} if path.is_file() else {}
            else:
                try:
                    paths = media_paths(svc._conn, self.key[1])
                except (OSError, ValueError):
                    paths = {}
            return versions, paths

    def fill(self, detail):
        self.detail = detail
        self.segs = detail.segments
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.segs))
        for row, s in enumerate(self.segs):
            stamp = QTableWidgetItem(_stamp(s.start_sec))
            stamp.setFlags(stamp.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, stamp)
            self.table.setItem(row, 1, QTableWidgetItem(s.speaker or ""))
            self.table.setItem(row, 2, QTableWidgetItem(s.text))
        self.table.blockSignals(False)
        self.table.resizeRowsToContents()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.table.resizeRowsToContents()

    def update_versions(self, versions):
        self.versions.clear()
        for n, date in versions:
            self.versions.addItem(f"v{n} · {date} UTC" if n else "v0 · Original", n)
        if len(versions) > 1:
            self.versions.setCurrentIndex(1)

    def ready(self, data):
        versions, paths = data
        if versions[0][0] >= self.version:
            self.update_versions(versions)
        if not paths:
            self.audio_info.setText(
                "Sem gravação acessível. A revisão de texto continua disponível."
            )
            return
        self.player = Player(paths)
        self.audio_info.setText(
            "Clique no horário para ouvir a fala. Use os controles para ajustar só a reprodução."
        )
        self.play_button.setEnabled(True)
        self.seek.setEnabled(True)
        for name in paths:
            label = {"mic": "Microfone", "loopback": "Sistema", "file": "Arquivo"}[name]
            mute = QPushButton(label)
            mute.setCheckable(True)
            mute.setAutoDefault(False)
            mute.setToolTip("Silenciar ou reativar esta faixa")
            volume = QSlider(Qt.Orientation.Horizontal)
            volume.setAccessibleName(f"Volume · {label}")
            volume.setRange(0, 100)
            volume.setValue(100)

            def change(_, key=name, m=mute, v=volume, title=label):
                self.player.gains[key] = 0 if m.isChecked() else v.value() / 100
                m.setText(title + (" · mudo" if m.isChecked() else ""))

            mute.toggled.connect(change)
            volume.valueChanged.connect(change)
            self.levels.addWidget(mute)
            self.levels.addWidget(volume)

    def toggle(self):
        if self.player.playing:
            self.player.pause()
        else:
            self.player.play()

    def listen(self, row, column):
        if column == 0 and self.player:
            self.player.play(self.segs[row].start_sec)

    def seek_action(self, action):
        if not self.seek.isSliderDown():
            self.seek.setValue(self.seek.sliderPosition())
            self.jump()

    def jump(self):
        pos = self.seek.value() / 1000
        if self.player.playing:
            self.player.play(pos)
        else:
            self.player.position = pos

    def tick(self):
        if not self.player:
            return
        pos = self.player.position
        self.play_button.setText("Ⅱ Pausar" if self.player.playing else "▶ Ouvir")
        self.clock.setText(_stamp(pos) + " / " + _stamp(self.seek.maximum() / 1000))
        if self.player.error:
            self.audio_info.setText(self.player.error)
        if not self.seek.isSliderDown():
            self.seek.setValue(int(pos * 1000))
        if self.player.playing and self.table.state() != QAbstractItemView.State.EditingState:
            row = next((i for i, s in enumerate(self.segs) if s.start_sec <= pos < s.end_sec), -1)
            if row >= 0 and self.table.currentRow() != row:
                self.table.setCurrentCell(row, 0)

    def copy_text(self):
        from PySide6.QtWidgets import QApplication

        text = " ".join(self.table.item(i, 2).text().strip() for i in range(self.table.rowCount()))
        QApplication.clipboard().setText(text)

    def locate(self):
        n = self.table.rowCount()
        term = _fold(self.find.text().strip())
        for offset in range(1, n + 1):
            i = (self.table.currentRow() + offset) % n
            if any(term in _fold(self.table.item(i, col).text()) for col in (1, 2)):
                self.table.setCurrentCell(i, 2)
                self.table.scrollToItem(self.table.item(i, 2))
                return

    def rename(self):
        i = self.table.currentRow()
        if i < 0 or not (old := self.table.item(i, 1).text().strip()):
            QMessageBox.information(
                self, "Falante", "Selecione uma fala com nome ou edite a coluna Falante."
            )
            return
        matches = [j for j in range(len(self.segs)) if self.table.item(j, 1).text().strip() == old]
        new, ok = QInputDialog.getText(
            self, "Renomear na sessão", f"Novo nome para {len(matches)} fala(s)", text=old
        )
        if ok and new.strip():
            for j in matches:
                self.table.item(j, 1).setText(new.strip())

    def edit(self, item):
        row = item.row()
        self.pending[self.segs[row].idx] = (
            self.table.item(row, 2).text(),
            self.table.item(row, 1).text(),
        )
        self.table.resizeRowToContents(row)
        self.status.setText("Alterações pendentes")
        self.autosave.start()

    def announce_saved(self):
        self.status.setText(f"Salvo · v{self.version}")

    def save(self, checked=False, *, restore=None):
        if self.saving:
            return
        self.autosave.stop()
        if not self.pending and restore is None:
            return
        delta, self.pending = self.pending, {}
        self.saving = True
        self.status.setText("Salvando…")
        if restore is not None:
            self.table.setEnabled(False)

        def failed(exc):
            self.pending = {**delta, **self.pending}
            self.failed(exc)

        expected = self.version
        self.tasks.submit(lambda: _write(self.key, delta, expected, restore), self.saved, failed)

    def saved(self, data):
        self.version, versions, detail = data
        self.saving = False
        self.table.setEnabled(True)
        self.update_versions(versions)
        if detail:
            self.fill(detail)
        self.announce_saved()
        if self.pending:
            self.save()
        elif self.closing:
            self.reject()

    def failed(self, exc):
        self.table.setEnabled(True)
        self.closing = False
        self.saving = False
        self.status.setText("Falha ao salvar ou abrir")
        discard = QMessageBox.StandardButton.Discard
        retry = QMessageBox.StandardButton.Retry
        cancel = QMessageBox.StandardButton.Cancel
        choice = QMessageBox.warning(
            self, "Falha ao salvar", str(exc), retry | discard | cancel, cancel
        )
        if choice == discard:
            self.pending.clear()
            self.reject()
        elif choice == retry:
            self.save()

    def selected(self):
        if self.pending or self.saving:
            self.save()
            self.status.setText("Aguarde o salvamento")
            return None
        return self.versions.currentData()

    def compare(self):
        number = self.selected()
        if number is None:
            return

        def diff():
            with closing(SessionService()) as svc:

                def lines(n):
                    return [
                        f"{_stamp(s.start_sec)} {s.speaker or '—'} · {s.text}"
                        for s in svc.get_session_detail(*self.key, n).segments
                    ]

                return "\n".join(
                    unified_diff(
                        lines(number),
                        lines(self.version),
                        f"v{number}",
                        f"v{self.version}",
                        lineterm="",
                    )
                )

        self.tasks.submit(
            diff, self.show_diff, lambda e: QMessageBox.warning(self, "Comparação", str(e))
        )

    def show_diff(self, text):
        dialog = QDialog(self)
        dialog.setWindowTitle("Comparação · − anterior   + atual")
        layout = QVBoxLayout(dialog)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text or "Nenhuma alteração.")
        layout.addWidget(view)
        dialog.resize(740, 410)
        dialog.exec()

    def restore(self):
        number = self.selected()
        if (
            number is not None
            and number != self.version
            and QMessageBox.question(self, "Restaurar versão", f"Usar v{number} como nova revisão?")
            == QMessageBox.StandardButton.Yes
        ):
            self.save(restore=number)

    def reject(self):
        self.setFocus()
        if self.player:
            self.player.pause()
        if self.pending or self.saving:
            self.closing = True
            self.save()
            return
        super().reject()
