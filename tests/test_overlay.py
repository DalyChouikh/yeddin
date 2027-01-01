"""The status on the desktop, with real windows on a real desktop."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QRect


def _of_the_desktop() -> dict[str, str]:
    """The other tests draw without a screen."""
    return {k: v for k, v in os.environ.items() if k not in {"QT_QPA_PLATFORM", "QT_QUICK_BACKEND"}}


@pytest.fixture(scope="module")
def seen(tmp_path_factory):
    if not os.environ.get("YEDDIN_DESKTOP_TESTS"):
        pytest.skip("opens windows; set YEDDIN_DESKTOP_TESTS=1 to run it")
    script = [sys.executable, str(Path(__file__).with_name("overlay_desktop.py"))]
    if sys.platform == "linux":
        script = ["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", *script]
    env = _of_the_desktop()
    ended = subprocess.run(script, capture_output=True, text=True, env=env, timeout=90, check=False)  # noqa: S603
    print(ended.stdout, ended.stderr[-3000:])
    assert ended.returncode == 0
    return json.loads(ended.stdout.splitlines()[-1])


def test_the_capsule_is_there_as_long_as_the_camera_runs(seen):
    assert not seen["open"]["capsule"]
    for step in ("asleep", "closed", "awake", "opened again", "closed again", "control off", "control on", "camera on"):
        assert seen[step]["capsule"], step
        assert seen[step]["edges"] == (step != "control off"), step


def test_the_window_draws_its_own_title_bar_only_on_windows(seen):
    """Fails when a new version of Qt draws its own somewhere else: then see title_bar.py."""
    assert (seen["title bar"] > 0) == (sys.platform == "win32")


def test_the_window_opens_beside_the_taskbar_and_not_under_it(seen):
    """GitHub's screens are smaller than the window."""
    window, area, _ = (QRect(*sides) for sides in seen["place"])
    assert area.contains(window), seen["place"]


def test_a_closed_window_lets_go_of_the_keyboard(seen):
    for step in ("closed", "awake", "closed again"):
        assert (seen[step]["window"], seen[step]["keyboard"]) == (False, False), step


def test_nothing_is_left_once_the_camera_is_off(seen):
    assert seen["camera off"] == {"window": False, "keyboard": False, "capsule": False, "edges": False}


@pytest.mark.skipif(sys.platform != "win32", reason="about what Windows and its programs do")
def test_the_capsule_comes_back_whatever_happened_to_it():
    """Another program's window over it, the desktop shown, the graphics driver started again."""
    if not os.environ.get("YEDDIN_DESKTOP_TESTS"):
        pytest.skip("opens windows; set YEDDIN_DESKTOP_TESTS=1 to run it")
    script = [sys.executable, str(Path(__file__).with_name("overlay_windows.py"))]
    env = _of_the_desktop()
    ended = subprocess.run(script, capture_output=True, text=True, env=env, timeout=120, check=False)  # noqa: S603
    print(ended.stdout, ended.stderr[-3000:])
    assert ended.returncode == 0
    seen = json.loads(ended.stdout.splitlines()[-1])
    assert [step for step, there in seen.items() if not there] == []


@pytest.mark.skipif(sys.platform == "linux", reason="Xvfb has no window manager; test_linux_io.py does it there")
def test_the_window_in_front_is_known():
    if not os.environ.get("YEDDIN_DESKTOP_TESTS"):
        pytest.skip("opens windows; set YEDDIN_DESKTOP_TESTS=1 to run it")
    script = [sys.executable, str(Path(__file__).with_name("front_desktop.py"))]
    env = _of_the_desktop()
    ended = subprocess.run(script, capture_output=True, text=True, env=env, timeout=60, check=False)  # noqa: S603
    print(ended.stdout, ended.stderr[-3000:])
    assert ended.returncode == 0
    seen = json.loads(ended.stdout.splitlines()[-1])
    assert [seen[name]["full_screen"] for name in ("ordinary", "whole screen")] == [False, True]
    assert "python" in seen["whole screen"]["program"].casefold()
    assert seen["whole screen"]["title"] == "Plans, whole screen"


@pytest.mark.skipif(sys.platform == "linux", reason="Xvfb can't show see-through windows")
def test_the_spotlight_leaves_the_place_around_the_cursor_as_it_is():
    """A window over the whole screen may turn out black instead of see-through, or swallow the clicks."""
    if not os.environ.get("YEDDIN_DESKTOP_TESTS"):
        pytest.skip("opens windows; set YEDDIN_DESKTOP_TESTS=1 to run it")
    script = [sys.executable, str(Path(__file__).with_name("spotlight_desktop.py"))]
    env = _of_the_desktop()
    ended = subprocess.run(script, capture_output=True, text=True, env=env, timeout=90, check=False)  # noqa: S603
    print(ended.stdout, ended.stderr[-3000:])
    assert ended.returncode == 0
    seen = json.loads(ended.stdout.splitlines()[-1])
    for step in ("before", "open hand"):
        assert min(seen[step]) > 240, step
    for step in ("pointing", "clicking"):
        assert seen[step][0] > 240, step
        assert 80 < seen[step][1] < 135, step
    assert seen["clicks"] == 1
