from datetime import date, datetime

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from app.ui import formatting
from app.ui.theme import DARK, LIGHT, ROOT, app_icon, theme


def _luminance(value):
    def channel(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    color = QColor(value)
    red, green, blue = map(channel, (color.redF(), color.greenF(), color.blueF()))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(a, b):
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("tokens", [LIGHT, DARK], ids=["claro", "escuro"])
def test_contrast(tokens):
    areas = ("bg", "surface", "sunken", "selected")
    text = [(ink, area) for ink in ("text", "muted") for area in areas]
    text += [("action", "bg"), ("action", "surface"), ("on_action", "action")]
    text += [("on_action", "action_hover"), ("on_marker", "marker"), ("on_record", "record")]
    text += [("danger", area) for area in ("bg", "surface", "selected", "danger_soft")]
    text += [("text", "danger_soft")]
    for ink, area in text:
        assert _contrast(tokens[ink], tokens[area]) >= 4.5, (ink, area)
    # Contorno de campos e texto de controles desativados.
    for area in ("bg", "surface"):
        assert _contrast(tokens["line_strong"], tokens[area]) >= 3, area


def test_every_style_token_icon_and_font_exists():
    QApplication.instance() or QApplication([])
    assert LIGHT.keys() == DARK.keys()
    for mode in ("light", "dark"):
        theme.install(mode)
        assert theme.dark is (mode == "dark")
        assert "$" not in theme.stylesheet()
        for path in (ROOT / "icons").glob("*.svg"):
            assert not theme.icon(path.stem).isNull()
    assert theme.family and not app_icon().isNull()
    theme.install("system")


@pytest.mark.parametrize(
    "seconds,text", [(None, "0:00"), (59.9, "0:59"), (192, "3:12"), (3725, "1:02:05")]
)
def test_duration(seconds, text):
    assert formatting.duration(seconds) == text


def test_dates_and_titles():
    today = date(2026, 12, 27)
    groups = {
        datetime(2026, 12, 27, 9): "Hoje",
        datetime(2026, 12, 26, 23): "Ontem",
        datetime(2026, 12, 22): "Últimos 7 dias",
        datetime(2026, 3, 2): "Março",
        datetime(2025, 3, 2): "Março de 2025",
    }
    for instant, name in groups.items():
        assert formatting.day_group(instant, today) == name
    assert formatting.session_title("batch", "/a/Aula 03.mkv", None) == "Aula 03.mkv"
    local = datetime(2026, 12, 27, 20, 18).astimezone().isoformat()
    assert formatting.session_title("realtime", "balanced", local) == "Gravação de 27 dez, 20:18"
    assert formatting.file_stem("realtime", "balanced", local) == "gravacao-2026-12-27-20h18"
    assert formatting.parse_time("sem data") is None
