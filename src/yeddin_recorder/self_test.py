"""``--self-test FOLDER``: a whole session with a simulated person, a picture of every page, and the file it leaves.

The build runs it in the packaged program. Yeddin's own tracking looks at a picture too, so that a missing part shows.
"""

from __future__ import annotations

import faulthandler
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import override

import numpy as np
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from yeddin.bootstrap import build_tracker
from yeddin.core.settings import Settings
from yeddin.ui.app import prepare
from yeddin_recorder.guide import LOWER, LYING, ORDINARY, SITTING, View
from yeddin_recorder.keeping import Received
from yeddin_recorder.simulated import Person
from yeddin_recorder.window import Interface, Page, Recorder
from yeddin_recorder.words import learn
from yeddin_recorder.worker import Devices, second_look

log = logging.getLogger(__name__)
SIZE = (1040, 720)
PATIENCE_S = 240


class _Problems(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.found: list[str] = []

    @override
    def emit(self, record: logging.LogRecord) -> None:
        self.found.append(record.getMessage())


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(condition: Callable[[], bool], what: str, seconds: float = 40) -> None:
    for _ in range(round(seconds * 50)):
        if condition():
            return
        wait(20)
    raise TimeoutError(what)


def watched(recorder: Recorder) -> Callable[[], View | None]:
    """What the person reads."""

    def asked() -> View | None:
        part = worker.part if (worker := recorder.worker) is not None else None
        return None if part is None else part.guide.view()

    return asked


def _track(settings: Settings) -> None:
    """A picture through Yeddin's tracking and the second look, which find no hand in it."""
    picture = np.full((480, 640, 3), 90, np.uint8)
    tracker, look = build_tracker(settings), second_look(settings)
    try:
        hands = tracker.detect(picture, 1, settings.control.dominant_hand)
        if hands or look.update(picture, 1, found=False, searched=False) is not None:
            log.warning("a hand in an empty picture")
    finally:
        tracker.close()
        look.close()


class _Session:
    """Goes through the pages as a user would, and takes a picture of each."""

    def __init__(self, folder: Path, language: str) -> None:
        self._folder, self._language = folder, language
        self.person = Person()
        self.recorder = Recorder(
            language, Devices(self.person), places=lambda: [folder], upload_to="https://example.org"
        )
        self.person.asked = watched(self.recorder)
        self.person.answer = lambda: self.recorder.answer(again=False)
        self.interface = Interface(self.recorder)
        self.interface.window.resize(*SIZE)

    def picture(self, name: str) -> None:
        self.interface.window.grabWindow().save(str(self._folder / f"{self._language}-{name}.png"))

    def stop_at(self, name: str, reached: Callable[[View], bool]) -> None:
        """The person stands still while the picture is taken."""
        self.person.stops_when = reached
        self.person.stopped.clear()
        until(self.person.stopped.is_set, name)
        wait(900)
        self.picture(name)

    def run(self) -> Path:
        recorder, person = self.recorder, self.person
        wait(1200)
        self.picture("1-welcome")
        recorder.agree()
        recorder.setHand("Right")
        wait(600)
        self.picture("2-questions")
        recorder.setBefore("No")
        recorder.answered()
        until(lambda: recorder.image is not None, "the camera's picture")
        wait(700)
        self.picture("3-camera")
        person.hidden = True
        person.stops_when = lambda v: v.stuck
        recorder.begin()
        self.stop_at("4-hand-not-seen", lambda v: v.stuck)
        person.hidden = False
        self.stop_at("5-open-hand", lambda v: v.name == "open_palm/1" and v.value > 0.6)
        self.stop_at("6-good", lambda v: v.cheering)
        recorder.answer(again=True)
        self.stop_at("7-lower", lambda v: v.words == LOWER)
        self.stop_at("8-dot", lambda v: v.name == "point/follow" and v.value > 0.3)
        self.stop_at("9-flick", lambda v: v.name == "flick_up" and v.value > 0.5)
        person.go_on()
        until(lambda: recorder.at is Page.MORE, "the end of the first part")
        wait(700)
        self.picture("10-more")
        self.person.answer = lambda: None  # out of reach
        assert recorder.kept is not None  # noqa: S101 - the page says so
        return recorder.kept

    def extras(self) -> None:
        recorder = self.recorder
        recorder.lieDown()
        until(lambda: recorder.image is not None, "the camera's picture")
        wait(700)
        self.picture("11-lying")
        person = self.person
        person.stops_when = lambda v: v.cheering
        recorder.begin()
        self.stop_at("11-lying-good", lambda v: v.cheering)
        person.go_on()
        until(lambda: recorder.at is Page.MORE, "the end of the second part")
        person.stops_when = lambda v: v.left_s < 420
        recorder.leaveRunning()
        self.stop_at("12-ordinary", lambda v: v.left_s < 420)
        person.go_on()
        until(lambda: recorder.at is Page.MORE, "the end of the ten minutes")
        wait(700)
        self.picture("13-everything")

    def end(self) -> None:
        self.recorder.finish()
        wait(700)
        self.picture("14-done")
        self.person.unplugged = True
        self.recorder.lieDown()
        until(lambda: self.recorder.at is Page.ERROR, "the news that the camera is gone")
        wait(700)
        self.picture("15-error")
        if not self.interface.close():
            log.warning("the camera's thread stays")


def _check(file: Path) -> None:
    """The file reads again, and has every step in it."""
    received = Received.load(file)
    there = {received.recording.segments[n].name for n in set(received.recording.segment.tolist()) if n >= 0}
    if missing := {task.segment.name for task in (*SITTING, *LYING, *ORDINARY)} - there:
        log.warning("not in the file: %s", ", ".join(sorted(missing)))
    log.info("%s: %.1f MB, %d pictures", file.name, file.stat().st_size / 1e6, len(received.recording.t_ms))


def run_self_test(folder: Path, languages: Sequence[str] = ("ar", "fr", "en")) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    stuck = (folder / "stuck.txt").open("w", encoding="utf-8")
    faulthandler.dump_traceback_later(PATIENCE_S, exit=True, file=stuck)  # where every thread is, if it hangs
    problems = _Problems()
    logging.getLogger().addHandler(problems)
    prepare()
    app = QApplication(sys.argv[:1])
    learn()
    try:
        _track(Settings())
        for language in languages:
            session = _Session(folder, language)
            file = session.run()
            session.extras()
            session.end()
            _check(file)
    except Exception:
        log.exception("The self-test stopped")
    # The camera that goes away is part of the test.
    found = [said for said in problems.found if said != "The camera stopped sending pictures."]
    (folder / "result.txt").write_text("\n".join(found) or "ok\n", encoding="utf-8")
    faulthandler.cancel_dump_traceback_later()
    stuck.close()
    del app
    return 1 if found else 0
