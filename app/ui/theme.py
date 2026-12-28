"""Identidade visual: cores, fonte, ícones e troca entre claro e escuro.

O amarelo de marca-texto fica reservado para a fala que toca, o resultado da busca,
os destaques e o progresso. Os demais elementos usam os tons de petróleo.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from string import Template

from PySide6.QtCore import QByteArray, QDir, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from app.core.logging import get_logger

log = get_logger(__name__)

ROOT = Path(__file__).parent
FONT_FAMILY = "Atkinson Hyperlegible Next"

LIGHT = {
    "bg": "#f6f8f8",
    "surface": "#ffffff",
    "sunken": "#eaf0f0",
    "selected": "#dbe8e8",
    "line": "#d5dedf",
    "line_strong": "#768b90",
    "text": "#12262b",
    "muted": "#54686d",
    "action": "#0f5257",
    "action_hover": "#0b3f43",
    "on_action": "#ffffff",
    "marker": "#ffe14d",
    "on_marker": "#12262b",
    "danger": "#a93226",
    "danger_soft": "#fbeae8",
    "record": "#c0392b",
    "on_record": "#ffffff",
}
DARK = {
    "bg": "#0f1e22",
    "surface": "#16292e",
    "sunken": "#0b171a",
    "selected": "#22404a",
    "line": "#294147",
    "line_strong": "#6d868c",
    "text": "#e4edee",
    "muted": "#9bb0b5",
    "action": "#5fb3b5",
    "action_hover": "#7fc8ca",
    "on_action": "#0b1a1d",
    "marker": "#f2d23c",
    "on_marker": "#12262b",
    "danger": "#f2a097",
    "danger_soft": "#3a2423",
    "record": "#e8776c",
    "on_record": "#1c0d0b",
}


class Theme(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.mode = "system"
        self.dark = False
        self.family = ""
        self._installed = False
        self._system_dark = False
        self._applying = False

    # ── Aplicação ─────────────────────────────────────────────────────────

    def install(self, mode: str = "system") -> None:
        """Prepara o aplicativo uma vez e aplica o tema escolhido."""
        app = QApplication.instance()
        if not self._installed:
            self._installed = True
            self._system_dark = app.palette().window().color().lightness() < 128
            QDir.addSearchPath("ui", str(ROOT))
            app.setStyle("Fusion")
            self._load_fonts()
            app.styleHints().colorSchemeChanged.connect(self._system_changed)
        self.set_mode(mode)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        hints = QApplication.instance().styleHints()
        if hasattr(hints, "setColorScheme"):  # Qt 6.8 ou mais recente
            schemes = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}
            self._applying = True
            try:
                hints.setColorScheme(schemes.get(mode, Qt.ColorScheme.Unknown))
            finally:
                self._applying = False
        self._apply()

    def _system_changed(self, *_) -> None:
        if not self._applying and self.mode == "system":
            self._apply()

    def _is_dark(self) -> bool:
        if self.mode != "system":
            return self.mode == "dark"
        scheme = QApplication.instance().styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Unknown:
            return self._system_dark
        return scheme == Qt.ColorScheme.Dark

    def _apply(self) -> None:
        self.dark = self._is_dark()
        app = QApplication.instance()
        app.setPalette(self._palette())
        app.setStyleSheet(self.stylesheet())
        for widget in app.allWidgets():
            if name := widget.property("iconName"):
                widget.setIcon(self.icon(name, widget.property("iconToken")))
        self.changed.emit()

    def _load_fonts(self) -> None:
        for path in sorted((ROOT / "fonts").glob("*.ttf")):
            if QFontDatabase.addApplicationFont(str(path)) < 0:
                log.warning("font_unavailable", file=path.name)
        if FONT_FAMILY in QFontDatabase.families():
            self.family = FONT_FAMILY
            QApplication.instance().setFont(self.font(14))

    # ── Consulta ──────────────────────────────────────────────────────────

    @property
    def tokens(self) -> dict[str, str]:
        return DARK if self.dark else LIGHT

    def color(self, name: str) -> QColor:
        return QColor(self.tokens[name])

    def font(self, pixels: int, weight: int = 400) -> QFont:
        font = QFont(self.family) if self.family else QFont()
        font.setPixelSize(pixels)
        font.setWeight(QFont.Weight(weight))
        return font

    def icon(self, name: str, token: str = "text") -> QIcon:
        return _icon(name, self.tokens[token], self.tokens["line_strong"])

    def set_icon(self, widget, name: str, token: str = "text") -> None:
        """Ícone que acompanha a troca de tema."""
        widget.setProperty("iconName", name)
        widget.setProperty("iconToken", token)
        widget.setIcon(self.icon(name, token))

    def stylesheet(self) -> str:
        template = Template((ROOT / "styles" / "base.qss").read_text(encoding="utf-8"))
        family = f'font-family: "{self.family}";' if self.family else ""
        return template.substitute(
            self.tokens, font=family, variant="dark" if self.dark else "light"
        )

    def _palette(self) -> QPalette:
        role = QPalette.ColorRole
        palette = QPalette()
        for target, token in (
            (role.Window, "bg"),
            (role.WindowText, "text"),
            (role.Base, "surface"),
            (role.AlternateBase, "sunken"),
            (role.Text, "text"),
            (role.Button, "surface"),
            (role.ButtonText, "text"),
            (role.ToolTipBase, "surface"),
            (role.ToolTipText, "text"),
            (role.PlaceholderText, "muted"),
            (role.Highlight, "action"),
            (role.HighlightedText, "on_action"),
            (role.Link, "action"),
        ):
            palette.setColor(target, self.color(token))
        for target in (role.WindowText, role.Text, role.ButtonText):
            palette.setColor(QPalette.ColorGroup.Disabled, target, self.color("line_strong"))
        return palette


def _render(svg: str, size: int, ratio: int) -> QPixmap:
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size * ratio, size * ratio))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


@lru_cache(maxsize=256)
def _icon(name: str, color: str, disabled: str) -> QIcon:
    svg = (ROOT / "icons" / f"{name}.svg").read_text(encoding="utf-8")
    icon = QIcon()
    for size in (16, 18, 20, 24, 32):
        for ratio in (1, 2):
            icon.addPixmap(_render(svg.replace("currentColor", color), size, ratio))
            icon.addPixmap(
                _render(svg.replace("currentColor", disabled), size, ratio), QIcon.Mode.Disabled
            )
    return icon


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """Ícone do aplicativo. Sem o arquivo de imagem, usa o símbolo vetorial."""
    image = ROOT / "assets" / "icone.png"
    icon = QIcon()
    source = QPixmap(str(image)) if image.is_file() else QPixmap()
    svg = (ROOT / "icons" / "brand.svg").read_text(encoding="utf-8")
    for size in (16, 24, 32, 48, 64, 128, 256):
        if source.isNull():
            icon.addPixmap(_render(svg, size, 1))
        else:
            mode = Qt.TransformationMode.SmoothTransformation
            icon.addPixmap(source.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, mode))
    return icon


theme = Theme()
