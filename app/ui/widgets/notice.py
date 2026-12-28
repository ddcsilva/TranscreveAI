"""Aviso no topo da janela. Substitui os diálogos que interrompiam a cada evento."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout

from app.ui.widgets.controls import button, label, set_role


class Notice(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("notice")
        self._callback: Callable[[], object] | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 8, 8)
        layout.setSpacing(8)
        self.text = label(wrap=True)
        layout.addWidget(self.text, 1)
        self.action = button(slot=self._run)
        layout.addWidget(self.action)
        layout.addWidget(button(slot=self.hide, kind="quiet", icon="close", tip="Fechar aviso"))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(
        self,
        text: str,
        *,
        error: bool = False,
        action: str = "",
        callback: Callable[[], object] | None = None,
    ) -> None:
        self.text.setText(text)
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self._callback = callback
        set_role(self, "level", "error" if error else "info")
        # Erros ficam até a pessoa fechar.
        if error:
            self._timer.stop()
        else:
            self._timer.start(9000)
        self.show()

    def _run(self) -> None:
        callback, self._callback = self._callback, None
        self.hide()
        if callback:
            callback()
