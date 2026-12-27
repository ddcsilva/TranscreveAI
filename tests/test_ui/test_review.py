import time
from contextlib import closing

import numpy as np
import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from app.core import config
from app.core.events import SegmentEvent
from app.database.connection import get_connection
from app.database.library import Recorder, media_paths
from app.database.realtime_repo import RealtimeRepository
from app.database.session_service import SessionService
from app.realtime.playback import Player, mix
from app.ui.widgets.review import ReviewDialog
from app.ui.widgets.session_history import SessionHistoryWidget


def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(15)
        time.sleep(0.005)
    assert condition()


@pytest.fixture()
def meeting(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = config.Settings(_env_file=None, data_dir=tmp_path)
    settings.ensure_dirs()
    monkeypatch.setattr(config, "_settings", settings)
    with closing(get_connection()) as conn:
        repo = RealtimeRepository(conn)
        repo.start_session(
            "demo", profile="balanced", provider="local", model="small", language="pt", source="mix"
        )
        recorder = Recorder(conn, "demo", ("mic", "loopback"))
        recorder.write({"mic": np.ones(16000) * 0.25, "loopback": np.ones(16000) * 0.75})
        recorder.close()
        repo.append_event("demo", SegmentEvent("demo", 0, 0, 0.5, "Reunião", is_final=True))
        repo.append_event("demo", SegmentEvent("demo", 1, 0.5, 1, "quinta", is_final=True))
        repo.finish_session("demo")
        conn.execute("""INSERT INTO ai_summaries(id,session_id,source_type,summary_type,content,model_used)
                       VALUES('a','demo','realtime','final','quinta','local')""")
        yield conn
    app.processEvents()


def test_review_save_close_stale_notice_and_audio_only(meeting, monkeypatch):
    history = SessionHistoryWidget()
    history.show()
    calls = []
    history._insights_panel.generate_requested.connect(lambda *args: calls.append(args))
    try:
        wait_for(lambda: history._model.rowCount() == 1)
        history._ao_duplo_clique(history._model.index(0, 0))
        wait_for(history._review.isEnabled)
        dialog = ReviewDialog(history._detail, "reuniao", history)
        dialog.show()
        wait_for(lambda: dialog.player is not None)
        assert dialog.table.currentRow() == 0
        dialog.table.item(1, 2).setText("sexta")
        dialog.table.item(1, 1).setText("Ana")
        dialog.reject()
        wait_for(lambda: not dialog.isVisible())
        history._reload_detail()
        wait_for(lambda: bool(history._insights_panel.notice.text()))
        assert "desatualizada" in history._insights_panel.notice.text()
        assert history._detail.segments[1].speaker == "Ana"
        assert "sexta" in history._txt_segmentos.toPlainText()
        history._protect.click()
        wait_for(lambda: history._detail and history._detail.protected)
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Cancel)
        history._remove_audio.click()
        assert len(media_paths(meeting, "demo")) == 2
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
        history._remove_audio.click()
        wait_for(lambda: history._detail and history._detail.audio_count == 0)
        dialog = ReviewDialog(history._detail, parent=history)
        dialog.show()
        wait_for(lambda: bool(dialog.versions.count()))
        assert not dialog.play_button.isEnabled()
        dialog.restore()
        wait_for(lambda: dialog.version == 2)
        assert dialog.table.item(1, 2).text() == "quinta"
        dialog.reject()
        assert calls == []
    finally:
        history.close()


def test_player_seek_mute_and_unavailable_output(meeting, monkeypatch):
    import sys
    from contextlib import nullcontext
    from unittest.mock import Mock

    sounddevice = Mock()
    monkeypatch.setitem(sys.modules, "sounddevice", sounddevice)

    paths = media_paths(meeting, "demo")
    player = Player(paths)
    output = Mock()
    monkeypatch.setattr(sounddevice, "OutputStream", lambda **_: nullcontext(output))
    player.gains["loopback"] = 0
    player.play(0.5)
    wait_for(lambda: not player.playing)
    got = np.concatenate([call.args[0] for call in output.write.call_args_list])
    assert len(got) == 8000
    assert np.allclose(got, 0.25, atol=0.001)
    assert np.allclose(
        mix({"mic": np.ones(1), "loopback": np.ones(2)}, {"mic": 1, "loopback": 0.5}), [1, 0.5]
    )
    monkeypatch.setattr(sounddevice, "OutputStream", Mock(side_effect=OSError))
    player.play()
    wait_for(lambda: not player.playing)
    assert player.error
    with closing(SessionService()) as svc:
        assert svc.build_result("realtime", "demo").segments[1].text == "quinta"


def test_async_stop_on_close_is_responsive(meeting, monkeypatch, tmp_path):
    from threading import Event

    from app.realtime.realtime_pipeline import RealtimePipeline
    from app.ui.main_window import MainWindow

    monkeypatch.chdir(tmp_path)
    gate = Event()

    def finish(_):
        gate.wait(5)
        return "finished"

    monkeypatch.setattr(RealtimePipeline, "start", lambda _: None)
    monkeypatch.setattr(RealtimePipeline, "stop", finish)
    window = MainWindow()
    window.show()
    try:
        window.rt_fonte.setCurrentIndex(2)
        assert not window.rt_record.isChecked()
        window.rt_btn_iniciar.click()
        wait_for(window.rt_btn_parar.isEnabled)
        window._ao_segmento(SegmentEvent("rt-old", 0, 0, 1, "evento antigo", is_final=True))
        assert not window.painel_rt.toPlainText()
        window.close()
        assert "Finalizando" in window.rt_feedback.text()
        assert window.isVisible() and not window.rt_btn_exportar.isEnabled()
    finally:
        gate.set()
        window.close()
        wait_for(lambda: not window.isVisible())
    assert not window.thread.isRunning()


def test_pause_resume_video_and_missing_file(meeting, tmp_path, monkeypatch):
    import subprocess
    import sys
    import threading
    from contextlib import nullcontext
    from unittest.mock import Mock

    sounddevice = Mock()
    monkeypatch.setitem(sys.modules, "sounddevice", sounddevice)

    video = tmp_path / "demo.mkv"
    audio = media_paths(meeting, "demo")["mic"]
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=16x16:d=1",
            "-i",
            str(audio),
            "-c:v",
            "ffv1",
            "-c:a",
            "copy",
            str(video),
        ],
        check=True,
        timeout=15,
    )
    output = Mock()
    at_second = threading.Event()
    resume = threading.Event()

    def write(_):
        if output.write.call_count == 2:
            at_second.set()
            resume.wait(5)

    output.write.side_effect = write
    monkeypatch.setattr(sounddevice, "OutputStream", lambda **_: nullcontext(output))
    player = Player({"file": video})
    player.play(0.6)
    assert at_second.wait(5)
    player.pause()
    resume.set()
    wait_for(lambda: not player.playing)
    assert player.position == pytest.approx(0.65)
    player.play()
    wait_for(lambda: not player.playing)
    assert not player.error and player.position == 0
    video.unlink()
    player.play()
    wait_for(lambda: not player.playing)
    assert player.error
