"""Versões de uma sessão: ver o que mudou e voltar para uma versão anterior."""

from __future__ import annotations

from contextlib import closing
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QTextBrowser,
    QVBoxLayout,
)

from app.database.session_service import SessionService
from app.ui import formatting
from app.ui.tasks import Tasks
from app.ui.theme import theme
from app.ui.widgets.controls import button, label


def version_name(number: int, date: str) -> str:
    if number == 0:
        return "Original"
    return f"Versão {number}, {formatting.when(formatting.parse_time(date))}"


def changes(key: tuple[str, str], old: int, new: int) -> list[tuple]:
    """Falas diferentes entre duas versões, como (início, antes, depois)."""
    with closing(SessionService()) as svc:
        before = svc.get_session_detail(*key, old).segments
        after = svc.get_session_detail(*key, new).segments

    def line(seg) -> str:
        return f"{seg.speaker}: {seg.text}" if seg.speaker else seg.text

    pairs = zip(before, after, strict=True)
    return [(a.start_sec, line(a), line(b)) for a, b in pairs if line(a) != line(b)]


class VersionsDialog(QDialog):
    """``chosen`` traz o número da versão a restaurar depois de aceito."""

    def __init__(self, key, current: int, versions: list[tuple[int, str]], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Versões")
        self.resize(760, 460)
        self.key = key
        self.current = current
        self.chosen: int | None = None
        self.tasks = Tasks(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Versões", "section"))
        body = QHBoxLayout()
        body.setSpacing(20)
        self.list = QListWidget()
        self.list.setFixedWidth(230)
        self.list.setAccessibleName("Versões")
        for number, date in versions:
            name = version_name(number, date) + (" (atual)" if number == current else "")
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, number)
            self.list.addItem(item)
        body.addWidget(self.list)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setProperty("role", "reading")
        body.addWidget(self.view, 1)
        layout.addLayout(body, 1)
        line = QHBoxLayout()
        line.addStretch(1)
        line.addWidget(button("Fechar", self.reject))
        self.restore = button("Voltar para esta versão", self._restore, kind="primary")
        line.addWidget(self.restore)
        layout.addLayout(line)
        self.list.currentItemChanged.connect(lambda *_: self._select())
        self.list.setCurrentRow(1 if len(versions) > 1 else 0)

    def selected(self) -> int:
        return self.list.currentItem().data(Qt.ItemDataRole.UserRole)

    def _select(self) -> None:
        number = self.selected()
        self.restore.setEnabled(number != self.current)
        if number == self.current:
            self.view.setPlainText("Esta é a versão em uso. Escolha outra para comparar.")
            return
        self.view.setPlainText("Comparando…")
        self.tasks.submit(
            lambda: changes(self.key, number, self.current),
            lambda rows: self._show(number, rows),
            lambda exc: self.view.setPlainText(f"Não foi possível comparar. {exc}"),
        )

    def _show(self, number: int, rows: list[tuple]) -> None:
        if number != self.selected():
            return
        if not rows:
            self.view.setPlainText("Esta versão é igual à atual.")
            return
        muted = theme.tokens["muted"]
        self.view.setHtml(
            "".join(
                f'<p style="margin-bottom:14px"><span style="color:{muted}">'
                f"{formatting.duration(start)}<br>Nesta versão: {escape(before)}</span>"
                f"<br>Agora: {escape(after)}</p>"
                for start, before, after in rows
            )
        )

    def _restore(self) -> None:
        self.chosen = self.selected()
        self.accept()
