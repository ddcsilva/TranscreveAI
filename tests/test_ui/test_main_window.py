from threading import Event

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from app.core import config
from app.core.events import SegmentEvent
from app.core.runtime import RuntimeInfo
from app.database.connection import get_connection
from app.settings.preferences import InterfacePreferences
from app.ui import main_window
from app.ui.main_window import LIBRARY, RECORD, MainWindow
from app.ui.pages import record as record_page
from app.ui.pages.settings import model_warning

from .conftest import wait_for

NO_GPU = RuntimeInfo(False, 0, None, "ffmpeg", "ffprobe")


@pytest.fixture()
def window(data, monkeypatch):
    monkeypatch.setattr(main_window, "probe_runtime", lambda: NO_GPU)
    monkeypatch.setattr(record_page, "list_microphones", list)
    monkeypatch.setattr(record_page, "list_loopback_devices", lambda: [object()])
    opened = []

    def build():
        widget = MainWindow()
        opened.append(widget)
        widget.show()
        return widget

    yield build
    for widget in opened:
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
        widget.close()
        wait_for(lambda w=widget: not w.isVisible())
        assert not widget.worker_thread.isRunning()
        # Janelas fechadas e vivas deixariam cada troca de tema mais lenta.
        widget.deleteLater()


def test_offline_startup_and_insight_model_choice(window, tmp_path):
    win = window()
    wait_for(lambda: win.runtime is not None)
    assert win.pages.count() == 3 and win.pages.currentIndex() == LIBRARY
    assert win.store.params(win.runtime).model == "turbo"
    win.preferences.llm.setCurrentIndex(1)
    assert "TRANSCREVEAI_LLM_PROVIDER" in (tmp_path / ".env").read_text()
    assert config.get_settings().ollama_model == "qwen3:8b"


def test_choices_survive_a_restart_and_can_be_restored(window):
    win = window()
    win.preferences._controls["model"].select("small")
    win.preferences._controls["diarize"].setChecked(True)
    win.preferences._controls["batch_size"].setValue(4)
    win.close()
    wait_for(lambda: not win.isVisible())
    again = window()
    params = again.store.params(NO_GPU)
    assert (params.model, params.diarize, params.batch_size) == ("small", True, 4)
    assert again.preferences._controls["model"].currentData() == "small"
    again.preferences.restore()
    assert again.preferences._controls["model"].currentData() == "turbo"
    assert not again.preferences._controls["diarize"].isChecked()
    assert InterfacePreferences.load(get_connection()) == InterfacePreferences()


def test_scrolling_over_a_field_does_not_change_it(window):
    win = window()
    win.show_page(2)
    combo = win.preferences._controls["model"]
    spot = QPointF(5, 5)
    event = QWheelEvent(
        spot,
        combo.mapToGlobal(spot),
        QPointF(0, -120).toPoint(),
        QPointF(0, -120).toPoint(),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(combo, event)
    assert combo.currentData() == "turbo"


@pytest.mark.parametrize(
    "model,language,task,warns",
    [
        ("turbo", "pt", "transcribe", False),
        ("turbo", "pt", "translate", True),
        ("small", "pt", "translate", False),
        ("distil-large-v3", "pt", "transcribe", True),
        ("distil-large-v3", "en", "transcribe", False),
    ],
)
def test_combinations_with_wrong_text_are_flagged(model, language, task, warns):
    assert bool(model_warning(model, language, task)) is warns


def test_files_dropped_before_the_probe_wait_for_it(window, monkeypatch, tmp_path):
    gate = Event()

    def slow_probe():
        gate.wait(5)
        return NO_GPU

    monkeypatch.setattr(main_window, "probe_runtime", slow_probe)
    win = window()
    media = tmp_path / "fala.wav"
    media.write_bytes(b"x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(media)), QUrl.fromLocalFile(str(tmp_path))])
    drop = QDropEvent(
        QPointF(50, 50),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    added = []
    monkeypatch.setattr(win.library, "add_files", added.append)
    win.dropEvent(drop)
    assert added == [] and win.notice.isHidden()
    gate.set()
    wait_for(lambda: added == [[str(media)]])


def test_missing_ffmpeg_is_explained_and_can_be_rechecked(window, monkeypatch):
    missing = RuntimeInfo(False, 0, None, None, None)
    monkeypatch.setattr(main_window, "probe_runtime", lambda: missing)
    win = window()
    wait_for(win.notice.isVisible)
    assert "FFmpeg" in win.notice.text.text()
    monkeypatch.setattr(main_window, "probe_runtime", lambda: NO_GPU)
    wait_for(lambda: not win._probe_thread.isRunning())
    win.notice.action.click()
    wait_for(lambda: win.runtime.ffmpeg_available)


def _capture(monkeypatch, stop):
    monkeypatch.setattr(record_page.RealtimePipeline, "start", lambda _: None)
    monkeypatch.setattr(record_page.RealtimePipeline, "stop", stop)


def test_async_stop_on_close_is_responsive(window, monkeypatch):
    gate = Event()

    def finish(_):
        gate.wait(5)
        return "finished"

    _capture(monkeypatch, finish)
    win = window()
    record = win.record
    wait_for(lambda: win.runtime is not None)
    win.show_page(RECORD)
    record.source_buttons["mix"].click()
    assert not record.record_audio.isChecked()
    try:
        record.start_button.click()
        wait_for(record.stop_button.isEnabled)
        record._show_segment(SegmentEvent("rt-old", 0, 0, 1, "evento antigo", is_final=True))
        assert not record.text.toPlainText()
        win.close()
        assert "Finalizando" in record.live_status.text()
        assert win.isVisible() and not record.stop_button.isEnabled()
    finally:
        gate.set()
    wait_for(lambda: not win.isVisible())


def test_live_text_is_corrected_in_place(window, monkeypatch):
    _capture(monkeypatch, lambda _: "finished")
    win = window()
    record = win.record
    wait_for(lambda: win.runtime is not None)
    record.start_button.click()
    wait_for(record.stop_button.isEnabled)
    sid = record.pipeline.session_id
    for index, text, partial in [
        (0, "bom", True),
        (1, "vamos", True),
        (0, "bom dia\npessoal", False),
        (1, "vamos começar", False),
    ]:
        record._show_segment(
            SegmentEvent(sid, index, index * 5, index * 5 + 4, text, is_partial=partial)
        )
    assert record.text.toPlainText().split("\n") == ["0:00\tbom dia pessoal", "0:05\tvamos começar"]
    record.stop()
    wait_for(lambda: record.state == "idle")


def test_incomplete_capture_says_why(window, monkeypatch):
    _capture(monkeypatch, lambda _: "partial")
    monkeypatch.setattr(
        record_page.RealtimePipeline, "problem", property(lambda _: "A conexão caiu.")
    )
    win = window()
    wait_for(lambda: win.runtime is not None)
    win.record.start_button.click()
    wait_for(win.record.stop_button.isEnabled)
    win.record.stop()
    wait_for(win.notice.isVisible)
    assert "incompleta" in win.notice.text.text() and "conexão caiu" in win.notice.text.text()


def test_start_failure_stays_on_the_page(window, monkeypatch):
    def fail(_):
        raise RuntimeError("microfone ocupado")

    monkeypatch.setattr(record_page.RealtimePipeline, "start", fail)
    win = window()
    wait_for(lambda: win.runtime is not None)
    win.record.start_button.click()
    wait_for(lambda: "microfone ocupado" in win.record.feedback.text())
    assert win.record.start_button.isEnabled() and win.record._stack.currentIndex() == 0


def test_cloud_profile_never_records_or_mixes(window):
    win = window()
    record = win.record
    record.source_buttons["mix"].click()
    record.record_audio.setChecked(True)
    record.profile.select("ultra_realtime")
    assert record.source == "mic"
    assert not record.record_audio.isEnabled() and not record.record_audio.isChecked()
    assert not record.source_buttons["mix"].isEnabled()
    record.profile.select("balanced")
    assert record.record_audio.isEnabled()


def test_theme_choice_is_applied_and_saved(window):
    from app.ui.theme import theme

    win = window()
    for mode, dark in (("dark", True), ("light", False)):
        win.preferences._controls["theme"].select(mode)
        assert theme.dark is dark
        assert InterfacePreferences.load(get_connection()).theme == mode


def test_startup_errors_become_readable(data, monkeypatch):
    from pydantic import ValidationError

    from app.main import _startup_message

    monkeypatch.setenv("TRANSCREVEAI_BATCH_SIZE", "muitos")
    with pytest.raises(ValidationError) as error:
        config.Settings(_env_file=None)
    assert "batch_size" in _startup_message(error.value)
