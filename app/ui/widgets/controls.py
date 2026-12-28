"""Peças de interface com o mesmo comportamento em todas as páginas."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import theme

_ICON_TOKENS = {"primary": "on_action", "record": "on_record", "danger": "danger"}


def label(text: str = "", role: str = "", *, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    # Nomes de arquivo e mensagens externas nunca são interpretados como HTML.
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    if role:
        widget.setProperty("role", role)
    return widget


def set_role(widget: QWidget, name: str, value: str) -> None:
    """Muda uma propriedade usada no estilo e reaplica as regras."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def button(
    text: str = "",
    slot: Callable[[], object] | None = None,
    *,
    kind: str = "",
    icon: str = "",
    tip: str = "",
) -> QPushButton:
    widget = QPushButton(text)
    widget.setAutoDefault(False)
    # O contorno de foco serve ao teclado. Um clique não precisa dele.
    widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if kind:
        widget.setProperty("kind", kind)
    if icon:
        theme.set_icon(widget, icon, _ICON_TOKENS.get(kind, "text"))
        widget.setIconSize(QSize(18, 18))
    if tip:
        widget.setToolTip(tip)
        if not text:
            widget.setAccessibleName(tip)
    if slot is not None:
        widget.clicked.connect(lambda _=False: slot())
    return widget


def open_menu(owner: QPushButton, menu: QMenu) -> None:
    """Abre o menu junto do botão, para cima quando não couber embaixo."""
    menu.ensurePolished()
    size = menu.sizeHint()
    corner = owner.mapToGlobal(owner.rect().bottomLeft())
    screen = owner.screen().availableGeometry()
    if corner.y() + size.height() > screen.bottom():
        corner = owner.mapToGlobal(owner.rect().topLeft()) - QPoint(0, size.height())
    corner.setX(min(corner.x(), screen.right() - size.width()))
    menu.popup(corner)


def rule() -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    return line


class ComboBox(QComboBox):
    """Rolar a página com o cursor em cima não troca a opção."""

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(18)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    def select(self, value) -> None:
        index = self.findData(value)
        if index < 0:
            self.addItem(str(value), value)
            index = self.count() - 1
        self.setCurrentIndex(index)


class SpinBox(QSpinBox):
    def __init__(self, low: int, high: int) -> None:
        super().__init__()
        self.setRange(low, high)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class Expander(QWidget):
    """Opções avançadas ficam a um clique, fora da primeira leitura."""

    def __init__(self, title: str) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.toggle = button(title, kind="quiet", icon="down")
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self._changed)
        layout.addWidget(self.toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self.body = QWidget()
        self.body.hide()
        layout.addWidget(self.body)

    def _changed(self, opened: bool) -> None:
        theme.set_icon(self.toggle, "up" if opened else "down")
        self.body.setVisible(opened)


class Meter(QWidget):
    """Nível de uma fonte de áudio, de 0 a 1."""

    def __init__(self, title: str) -> None:
        super().__init__()
        self.value = 0.0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        name = label(title, "muted")
        name.setFixedWidth(96)
        layout.addWidget(name)
        self._bar = _Bar(self)
        layout.addWidget(self._bar, 1)
        self.setAccessibleName(title)

    def set_value(self, value: float) -> None:
        self.value = min(1.0, max(0.0, value))
        self.setAccessibleDescription(f"{round(self.value * 100)}%")
        self._bar.update()


class _Bar(QWidget):
    def __init__(self, meter: Meter) -> None:
        super().__init__()
        self._meter = meter
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        area = QRectF(self.rect())
        painter.setBrush(theme.color("line"))
        painter.drawRoundedRect(area, 4, 4)
        # A escala com raiz deixa a fala normal visível sem estourar nos picos.
        area.setWidth(area.width() * self._meter.value**0.5)
        if area.width() >= 1:
            painter.setBrush(theme.color("action"))
            painter.drawRoundedRect(area, 4, 4)


def swipe(painter: QPainter, area: QRectF, color: QColor) -> None:
    """Traço de marca-texto: bordas levemente inclinadas, como o de uma caneta."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    slant = min(3.0, area.width() / 4)
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(area.left() + slant, area.top()),
                QPointF(area.right() + slant, area.top() + 1),
                QPointF(area.right() - slant, area.bottom()),
                QPointF(area.left() - slant, area.bottom() - 1),
            ]
        )
    )
    painter.restore()
