"""Exportação única para arquivos e gravações, com um ou mais formatos."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QVBoxLayout,
)

from app.core.config import get_settings
from app.database.session_service import SessionRow, SessionService
from app.exports import export
from app.ui.formatting import file_stem, session_title
from app.ui.tasks import Tasks
from app.ui.widgets.controls import button, label

FORMATS = [
    ("txt", "Texto (.txt)", "Só o texto, para qualquer editor"),
    ("md", "Markdown (.md)", "Texto com horários e falantes"),
    ("srt", "Legenda SRT (.srt)", "Para VLC, YouTube e editores de vídeo"),
    ("vtt", "Legenda VTT (.vtt)", "Para vídeo em páginas da web"),
    ("json", "Dados (.json)", "Falas, horários e parâmetros para outros programas"),
]


def write_exports(kind: str, sid: str, targets: dict[str, Path]) -> list[Path]:
    with closing(SessionService()) as service:
        result = service.build_result(kind, sid)
    if not result.segments:
        raise ValueError("Esta sessão não tem falas para exportar.")
    return [Path(export(result, fmt, path)) for fmt, path in targets.items()]


class ExportDialog(QDialog):
    # A escolha vale até fechar o aplicativo.
    _last_formats = ("txt",)
    _last_folder: Path | None = None

    def __init__(self, row: SessionRow, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Exportar")
        self.setMinimumWidth(480)
        self.row = row
        self.saved: list[Path] = []
        self.tasks = Tasks(self)
        self.stem = file_stem(row.source_type, row.title, row.started_at)
        self.folder = self._last_folder or get_settings().exports_dir

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)
        layout.addWidget(label("Exportar", "section"))
        name = session_title(row.source_type, row.title, row.started_at)
        layout.addWidget(label(name, "muted", wrap=True))
        layout.addSpacing(6)
        self.boxes: dict[str, QCheckBox] = {}
        for fmt, title, help_text in FORMATS:
            line = QHBoxLayout()
            box = QCheckBox(title)
            box.setAccessibleDescription(help_text)
            box.setChecked(fmt in self._last_formats)
            box.toggled.connect(self._refresh)
            self.boxes[fmt] = box
            line.addWidget(box)
            line.addStretch(1)
            line.addWidget(label(help_text, "small"))
            layout.addLayout(line)
        layout.addSpacing(6)
        line = QHBoxLayout()
        self.where = label(wrap=True)
        line.addWidget(self.where, 1)
        line.addWidget(button("Trocar pasta…", self.choose))
        layout.addLayout(line)
        self.error = label("", "error", wrap=True)
        self.error.hide()
        layout.addWidget(self.error)
        layout.addSpacing(6)
        line = QHBoxLayout()
        line.addStretch(1)
        line.addWidget(button("Cancelar", self.reject))
        self.confirm = button("Exportar", self.run, kind="primary")
        self.confirm.setDefault(True)
        line.addWidget(self.confirm)
        layout.addLayout(line)
        self._refresh()

    def formats(self) -> list[str]:
        return [fmt for fmt, box in self.boxes.items() if box.isChecked()]

    def _refresh(self) -> None:
        self.confirm.setEnabled(bool(self.formats()))
        self.where.setText(f"Salvar em {self.folder}")

    def choose(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        if path := QFileDialog.getExistingDirectory(self, "Pasta de destino", str(self.folder)):
            self.folder = Path(path)
            self._refresh()

    def run(self) -> None:
        targets = {fmt: self.folder / f"{self.stem}.{fmt}" for fmt in self.formats()}
        existing = [path.name for path in targets.values() if path.exists()]
        yes = QMessageBox.StandardButton.Yes
        no = QMessageBox.StandardButton.No
        if (
            existing
            and QMessageBox.question(
                self,
                "Substituir arquivos",
                "Já existe na pasta: " + ", ".join(existing) + ". Substituir?",
                yes | no,
                no,
            )
            != yes
        ):
            return
        self.confirm.setEnabled(False)
        self.error.hide()
        kind, sid = self.row.source_type, self.row.source_id
        self.tasks.submit(lambda: write_exports(kind, sid, targets), self._done, self._failed)

    def _done(self, paths: list[Path]) -> None:
        self.saved = paths
        ExportDialog._last_formats = tuple(self.formats())
        ExportDialog._last_folder = self.folder
        self.accept()

    def _failed(self, exc: BaseException) -> None:
        self.error.setText(f"Não foi possível exportar. {exc}")
        self.error.show()
        self._refresh()
