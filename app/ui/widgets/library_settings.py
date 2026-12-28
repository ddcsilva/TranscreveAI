"""Preferências e limpeza da biblioteca de reuniões."""

from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from app.core.config import get_settings
from app.database.connection import get_connection
from app.database.library import Preferences, cleanup, due_sessions, recover_interrupted
from app.ui import formatting
from app.ui.tasks import Tasks
from app.ui.widgets.controls import ComboBox, SpinBox, button, label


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


class LibrarySettings(QWidget):
    maintained = Signal()  # tarefas interrompidas já marcadas e limpeza feita

    def __init__(self):
        super().__init__()
        self.tasks = Tasks(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        form = QFormLayout()
        form.setVerticalSpacing(14)
        form.setHorizontalSpacing(24)
        layout.addLayout(form)
        with closing(get_connection()) as conn:
            prefs = Preferences.load(conn)
        self.path = QLineEdit(prefs.folder)
        self.path.setPlaceholderText(str(get_settings().data_dir / "recordings"))
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.path, 1)
        row.addWidget(button("Escolher…", self.choose))
        form.addRow("Pasta das gravações", row)
        self.days = ComboBox()
        self.days.addItem("Nunca", 0)
        for value in (7, 15, 30, 60, 90):
            self.days.addItem(f"Após {value} dias", value)
        self.days.addItem("Outro prazo", -1)
        index = self.days.findData(prefs.keep_days)
        self.days.setCurrentIndex(index if index >= 0 else self.days.count() - 1)
        self.custom = SpinBox(1, 36500)
        self.custom.setSuffix(" dias")
        self.custom.setValue(prefs.keep_days or 30)
        self.days.currentIndexChanged.connect(self.toggle)
        self.toggle()
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.days, 1)
        row.addWidget(self.custom)
        form.addRow("Apagar áudio antigo", row)
        self.limit = SpinBox(1, 1000)
        self.limit.setValue(prefs.revisions)
        self.limit.setToolTip("Além do texto original, que é sempre mantido.")
        form.addRow("Versões guardadas por sessão", self.limit)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button("Salvar", self.save, kind="primary"))
        row.addWidget(button("Verificar pendências", self.run))
        row.addStretch(1)
        layout.addLayout(row)
        self.status = label("", "small", wrap=True)
        layout.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.run)
        self.timer.start(3600000)
        self.run()

    def choose(self):
        target = QFileDialog.getExistingDirectory(self, "Pasta das gravações", self.path.text())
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
            titles = [
                formatting.session_title(
                    "realtime",
                    "",
                    conn.execute(
                        "SELECT started_at FROM realtime_sessions WHERE id=?", (sid,)
                    ).fetchone()[0],
                )
                for sid in due_sessions(conn, days)
            ]
            old = Preferences.load(conn)
        if days and old.keep_days != days and not self.confirm(days, titles):
            return
        self.run(prefs)

    def confirm(self, days, titles):
        yes = QMessageBox.StandardButton.Yes
        cancel = QMessageBox.StandardButton.Cancel
        now = (
            f"{len(titles)} já passaram do prazo e perdem o áudio agora."
            if len(titles) > 1
            else "Uma já passou do prazo e perde o áudio agora."
            if titles
            else "Nenhuma passou do prazo ainda."
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Apagar áudio antigo")
        box.setText(
            f"Apagar o áudio das gravações após {days} dias? {now} "
            "O texto e as gravações protegidas são mantidos."
        )
        if titles:
            box.setDetailedText("\n".join(titles))
        box.setStandardButtons(yes | cancel)
        box.setDefaultButton(cancel)
        return box.exec() == yes

    def run(self, prefs=None):
        if self.tasks.jobs:
            return
        self.setEnabled(False)
        self.tasks.submit(lambda: maintain(prefs), self.done, self.failed)

    def failed(self, exc):
        self.setEnabled(True)
        self.status.setText(f"Não foi possível salvar ou verificar. {exc}")

    def done(self, data):
        self.setEnabled(True)
        pending, size, files, unavailable = data
        lines = [f"As gravações ocupam {size / 1e6:.1f} MB.".replace(".", ",", 1)]
        if pending:
            lines.append(
                f"{formatting.plural(pending, 'arquivo aguarda', 'arquivos aguardam')} exclusão: "
                + ", ".join(files)
            )
        if unavailable:
            lines.append(
                f"{formatting.plural(unavailable, 'arquivo precisa', 'arquivos precisam')} de "
                "recuperação. Reconecte o disco e verifique."
            )
        self.status.setText("\n".join(lines))
        self.maintained.emit()
