"""Preferências e limpeza da biblioteca de reuniões."""

from contextlib import closing
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
)

from app.core.config import get_settings
from app.database.connection import get_connection
from app.database.library import Preferences, cleanup, due_sessions, recover_interrupted
from app.ui.tasks import Tasks


def maintain(prefs=None):
    with closing(get_connection()) as conn:
        if prefs:
            prefs.save(conn)
        recover_interrupted(conn)
        pending = cleanup(conn)
        files = [
            str(Path(row["root"]) / row["folder"] / (row["source"] + ".wav"))
            for row in conn.execute("SELECT * FROM pending_deletions")
        ]
        unavailable = conn.execute(
            "SELECT count(*) FROM recording_tracks t JOIN realtime_sessions s ON s.id=t.session_id WHERE state='writing' AND s.status!='running'"
        ).fetchone()[0]
        size = conn.execute("SELECT coalesce(sum(frames),0)*2 FROM recording_tracks").fetchone()[0]
        return pending, size, files, unavailable


class LibrarySettings(QGroupBox):
    def __init__(self):
        super().__init__("Gravações e revisões")
        self.tasks = Tasks(self)
        form = QFormLayout(self)
        with closing(get_connection()) as conn:
            prefs = Preferences.load(conn)
        self.path = QLineEdit(prefs.folder)
        self.path.setPlaceholderText(str(get_settings().data_dir / "recordings"))
        row = QHBoxLayout()
        row.addWidget(self.path)
        pick = QPushButton("Escolher…")
        pick.clicked.connect(self.choose)
        row.addWidget(pick)
        form.addRow("Novas gravações", row)
        self.days = QComboBox()
        for value in [0, 7, 15, 30, 60, 90, -1]:
            self.days.addItem(
                {0: "Somente exclusão manual", -1: "Personalizado"}.get(
                    value, f"Após {value} dias"
                ),
                value,
            )
        self.days.setCurrentIndex(max(-1, self.days.findData(prefs.keep_days)))
        if self.days.currentIndex() < 0:
            self.days.setCurrentIndex(self.days.count() - 1)
        self.custom = QSpinBox()
        self.custom.setRange(1, 36500)
        self.custom.setSuffix(" dias")
        self.custom.setValue(prefs.keep_days or 30)
        self.days.currentIndexChanged.connect(self.toggle)
        self.toggle()
        row = QHBoxLayout()
        row.addWidget(self.days)
        row.addWidget(self.custom)
        form.addRow("Limpeza de áudio", row)
        self.limit = QSpinBox()
        self.limit.setRange(1, 1000)
        self.limit.setValue(prefs.revisions)
        form.addRow("Versões por sessão, além do original", self.limit)
        row = QHBoxLayout()
        save = QPushButton("Salvar preferências")
        save.clicked.connect(self.save)
        row.addWidget(save)
        retry = QPushButton("Verificar pendências")
        retry.clicked.connect(self.run)
        row.addWidget(retry)
        form.addRow(row)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.run)
        self.timer.start(3600000)
        self.run()

    def choose(self):
        target = QFileDialog.getExistingDirectory(self, "Biblioteca de gravações", self.path.text())
        if target:
            self.path.setText(target)

    def toggle(self):
        self.custom.setVisible(self.days.currentData() == -1)

    def save(self):
        days = self.days.currentData()
        if days == -1:
            days = self.custom.value()
        prefs = Preferences(self.path.text().strip(), days, self.limit.value())
        with closing(get_connection()) as conn:
            affected = due_sessions(conn, days)
            due = len(affected)
            titles = [
                conn.execute(
                    "SELECT started_at || ' · ' || profile FROM realtime_sessions WHERE id=?",
                    (sid,),
                ).fetchone()[0]
                for sid in affected
            ]
            old = Preferences.load(conn)
        if days and old.keep_days != days:
            if titles:
                info = QMessageBox(self)
                info.setWindowTitle("Gravações afetadas")
                info.setText(
                    f"{due} reunião(ões) perderão o áudio. Confira as datas em UTC nos detalhes."
                )
                info.setDetailedText("\n".join(titles))
                info.setStandardButtons(
                    QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel
                )
                info.setDefaultButton(QMessageBox.StandardButton.Cancel)
                if info.exec() != QMessageBox.StandardButton.Ok:
                    return
            yes = QMessageBox.StandardButton.Yes
            cancel = QMessageBox.StandardButton.Cancel
            if (
                QMessageBox.question(
                    self,
                    "Ativar limpeza automática",
                    f"Apagar o áudio após {days} dias? {due} reunião(ões) já vencida(s) terão o áudio apagado agora. O texto será preservado.",
                    yes | cancel,
                    cancel,
                )
                != yes
            ):
                return
        self.run(prefs)

    def run(self, prefs=None):
        if self.tasks.jobs:
            return
        self.setEnabled(False)
        self.tasks.submit(lambda: maintain(prefs), self.done, self.failed)

    def failed(self, exc):
        self.setEnabled(True)
        self.status.setText(f"Verificação falhou. {exc}")

    def done(self, data):
        self.setEnabled(True)
        pending, size, files, unavailable = data
        self.status.setToolTip("\n".join(files))
        self.status.setText(
            f"Áudio registrado · {size / 1e6:.1f} MB    |    Faixas com exclusão pendente · {pending}"
            + (" (passe o mouse para ver os arquivos)" if pending else "")
            + (
                f" · {unavailable} faixa(s) para recuperar. Reconecte o disco e verifique as pendências."
                if unavailable
                else ""
            )
        )
