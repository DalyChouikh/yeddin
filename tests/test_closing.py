"""What becomes of the process when the window is closed. Seen from outside, as in the Task Manager."""

import os
import queue
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("app_process.py")
#: Far more than it takes (0.2 to 1 s), and less than the last way out, which must not be what ends it.
SOON = 8


class App:
    def __init__(self, home, *what):
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"}
        env |= {"LOCALAPPDATA": str(home), "XDG_DATA_HOME": str(home), "HOME": str(home)}
        env["PYTHONPATH"] = str(SCRIPT.parents[1] / "src")
        self.process = subprocess.Popen(  # noqa: S603
            [sys.executable, str(SCRIPT), *what],
            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )  # fmt: skip
        self.said, self._lines = [], queue.Queue()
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
            pytest.fail(f"the process stays; it said {self.said}")


@pytest.fixture
def start(tmp_path):
    apps = []

    def start(*what):
        apps.append(App(tmp_path, *what))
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
    assert app.ends() == 0


@pytest.fixture
def goes_quiet():
    """The address of a download that stands still half way, as when the internet is gone: nothing comes any more, and
    nothing says so."""
    lines = []
    with socket.create_server(("127.0.0.1", 0)) as server:

        def answer():
            line, _ = server.accept()
            lines.append(line)
            line.recv(10_000)
            line.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2000000\r\n\r\n" + bytes(1_000_000))

        threading.Thread(target=answer, daemon=True).start()
        yield f"http://127.0.0.1:{server.getsockname()[1]}/model.onnx"
    for line in lines:
        line.close()


@pytest.mark.parametrize("what", [[], ["camera"]], ids=" ".join)
def test_a_download_that_stands_still_cannot_keep_it(start, goes_quiet, tmp_path, what):
    app = start("quit", f"download={goes_quiet}", *what)
    app.until("closing the window")
    assert app.ends() == 0
    app.until("run_gui ended with 0", 1)
    (part,) = tmp_path.rglob("model.onnx.part")
    assert part.stat().st_size > 900_000, "what had arrived is lost"
