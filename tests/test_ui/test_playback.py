from contextlib import closing

import numpy as np
import pytest

from app.database.library import media_paths
from app.database.session_service import SessionService
from app.realtime.playback import Player, mix

from .conftest import wait_for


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
