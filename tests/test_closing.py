"""What becomes of the process when the window is closed. Seen from outside, as in the Task Manager."""

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("app_process.py")
#: Far more than it takes (0.2 to 1 s), and less than the last way out, which must not be what ends it.
SOON = 8
#: An installed Yeddin brings these along. Started from its source it gets them the first time, and a process that is
#: closed in the middle of that takes up to 10 s on Windows.
GET_READY = """
from yeddin.core.paths import models_dir
from yeddin.infrastructure.model_store import HAND_LANDMARKER, ensure_model
from yeddin.infrastructure.quiet_mediapipe import use_quiet_copy

ensure_model(HAND_LANDMARKER, models_dir())
use_quiet_copy()
"""


def surroundings(home):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"}
    env |= {"LOCALAPPDATA": str(home), "XDG_DATA_HOME": str(home), "HOME": str(home)}
    return env | {"PYTHONPATH": str(SCRIPT.parents[1] / "src")}


def installed(home):
    subprocess.run([sys.executable, "-c", GET_READY], env=surroundings(home), check=False)  # noqa: S603
    return home


def another(home, ready):
    return shutil.copytree(ready, home, copy_function=os.link)


class App:
    def __init__(self, home, *what):
        self.process = subprocess.Popen(  # noqa: S603
            [sys.executable, str(SCRIPT), *what],
            env=surroundings(home), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )  # fmt: skip
        self.home, self.said, self._lines = Path(home), [], queue.Queue()
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        for line in self.process.stdout:
            self._lines.put(line.strip())

    def until(self, text, seconds=30):
        end = time.monotonic() + seconds
        while text not in self.said:
            try:
                self.said.append(self._lines.get(timeout=max(0.01, end - time.monotonic())))
            except queue.Empty:
                pytest.fail(f"never said {text!r}, only {self.said}")

    def tell(self, word):
        self.process.stdin.write(f"{word}\n")
        self.process.stdin.flush()

    def ends(self, seconds=SOON):
        try:
            return self.process.wait(seconds)
        except subprocess.TimeoutExpired:
            pytest.fail(f"the process stays; {self.where()}")

    def where(self, seconds=6):
        """Where it hangs: with ``seconds`` more, its last way out has written that down and ended it."""
        try:
            after = f"ended later with {self.process.wait(seconds)}"
        except subprocess.TimeoutExpired:
            after = f"still there {seconds} s later"
        while not self._lines.empty():
            self.said.append(self._lines.get())
        files = [*self.home.rglob("yeddin.log"), *self.home.rglob("stuck.txt")]
        notes = [f"{file.name}:\n{file.read_text('utf-8', 'replace')[-6000:]}" for file in files]
        return "\n".join([f"{after}; it said {self.said}", *notes])


@pytest.fixture(scope="module")
def ready(tmp_path_factory):
    return installed(tmp_path_factory.mktemp("installed"))


@pytest.fixture
def start(tmp_path, ready):
    home, apps = another(tmp_path / "home", ready), []

    def start(*what):
        apps.append(App(home, *what))
        return apps[-1]

    yield start
    for app in apps:
        app.process.kill()
        app.process.wait()


@pytest.mark.parametrize("what", [["tray", "quit"], ["tray", "quit", "camera"], ["quit"], []], ids=" ".join)
def test_the_close_button_ends_the_process(start, what):
    """When Quit is chosen, and on a desktop with no place for the icon whatever is chosen."""
    app = start(*what)
    app.until("closing the window")
    assert app.ends() == 0
    app.until("run_gui ended with 0", 1)
    if "camera" in what:
        assert "camera off" in app.said


@pytest.mark.parametrize("word", ["quit", "end"])
def test_or_it_stays_until_it_is_told_to_quit(start, word):
    app = start("tray", "camera")
    app.until("still there")
    assert "window hidden" in app.said
    assert "camera off" not in app.said, "the hand still controls the computer"
    app.tell(word)
    assert app.ends() == 0
    app.until("camera off", 1)


def test_starting_it_again_shows_the_one_that_runs(start):
    first = start("tray")
    first.until("still there")
    second = start("tray")
    assert second.ends() == 0
    first.until("window shown", 5)
    assert first.process.poll() is None


def test_a_camera_that_hangs_cannot_keep_it(start):
    app = start("quit", "camera", "stuck")
    app.until("closing the window")
    assert "camera hangs" in app.said
    assert app.ends() == 0


def test_nor_can_one_that_still_starts(start):
    app = start("quit", "camera", "early")
    app.until("closing the window")
    assert app.ends() == 0
