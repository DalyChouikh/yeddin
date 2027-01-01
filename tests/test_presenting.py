"""What happens on the screen during a presentation: who notices it, and the light where somebody points."""

# ruff: noqa: F401, F811 - the fixtures of test_interface.py

import threading
import time

import pytest

from test_interface import MOUSE, SLEEPING, SWIPE, app, interface, nothing_left_over, packet, wait
from yeddin.application.gesture_control import ControlStatus
from yeddin.domain.gestures import Pose
from yeddin.domain.ports import FrontWindow
from yeddin.ui import presenting as presenting_module
from yeddin.ui.backend import Phase
from yeddin.ui.presenting import Presenting
from yeddin.ui.spotlight import Pointing

SHOW = FrontWindow("soffice.bin", "Presenting: talk", full_screen=True)
NOTES = FrontWindow("POWERPNT.EXE", "Presenter View", full_screen=True, kind="PodiumParent")
EDITOR = FrontWindow("soffice.bin", "talk.odp \u2014 LibreOffice Impress", full_screen=False)


class Front:
    """What the test puts in front."""

    see_through = True

    def __init__(self):
        self.window, self.looks, self.closed = EDITOR, 0, threading.Event()

    def look(self):
        self.looks += 1
        if isinstance(self.window, Exception):
            raise self.window
        return self.window

    def close(self):
        self.closed.set()


@pytest.fixture
def front(interface, monkeypatch):
    monkeypatch.setattr(presenting_module, "_LOOK_EVERY_S", 0.01)
    front = Front()
    interface.presenting._build = lambda: front
    return front


def until(true, seconds=3.0):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        wait(10)
    return true()


def test_a_presentation_is_noticed_only_while_the_camera_runs(interface, front):
    b = interface.backend
    front.window = SHOW
    wait(60)
    assert front.looks == 0
    b._set_phase(Phase.LIVE)
    assert until(lambda: b.presenting and interface.presenting.on_this_screen)
    front.window = NOTES
    assert until(lambda: not interface.presenting.on_this_screen)
    assert b.presenting, "the speaker's own view: the slides turn, and no light falls on the notes"
    front.window = EDITOR
    assert until(lambda: not b.presenting)
    front.window = SHOW
    assert until(lambda: b.presenting)
    b._set_phase(Phase.IDLE)
    assert not b.presenting
    assert front.closed.wait(2)


def test_nobody_is_asked_when_it_doesnt_matter(interface, front):
    b = interface.backend
    b.setOption("swipesFor", "videos")
    b.setOption("spotlight", False)
    b._set_phase(Phase.LIVE)
    wait(60)
    assert front.looks == 0
    b.setOption("spotlight", True)
    assert until(lambda: front.looks > 0)


def test_a_system_that_doesnt_answer_is_no_problem(interface, front):
    def refuse():
        raise OSError("No X server")

    interface.presenting._build = refuse
    interface.backend._set_phase(Phase.LIVE)
    wait(60)
    assert not interface.backend.presenting
    interface.backend._set_phase(Phase.IDLE)
    interface.presenting._build = lambda: front
    front.window = ValueError("something else")
    interface.backend._set_phase(Phase.LIVE)
    assert front.closed.wait(2)


def test_the_guide_shows_slides_during_a_presentation(interface, front):
    b = interface.backend
    b._set_phase(Phase.LIVE)
    front.window = SHOW
    assert until(lambda: b.presenting)
    assert "Next slide" in [h["action"] for h in b.hintsFor("swipe")]
    changed = []
    b.doing.modeChanged.connect(lambda: changed.append(1))
    b.show(packet(ControlStatus(SWIPE, slides=True)))
    assert changed
    assert "Next slide" in [h["action"] for h in b.doing.hints]


def test_pointing_is_meant_after_a_moment_and_survives_a_click():
    pointing = Pointing()

    def after(start, seconds, pose):
        return [pointing.update(start + i / 30, pose) for i in range(round(seconds * 30))]

    assert not any(after(0.0, 0.25, Pose.POINT))
    assert after(0.25, 0.2, Pose.POINT)[-1]
    assert all(after(0.45, 2.0, Pose.PINCH_INDEX))
    assert all(after(2.45, 0.5, Pose.NONE)), "a few pictures without a pose"
    assert not after(2.95, 0.5, Pose.OPEN_PALM)[-1]
    assert not any(after(3.45, 2.0, Pose.PINCH_INDEX)), "a pinch alone doesn't bring it"


def test_the_light_follows_the_finger_in_mouse_mode_only(interface, front, monkeypatch):
    b, spot, now = interface.backend, interface.spotlight, [0.0]
    spot._clock = lambda: now[0]

    def during(seconds, status):
        for _ in range(round(seconds * 30)):
            now[0] += 1 / 30
            b.show(packet(status))
        return spot.shown

    pointing = ControlStatus(MOUSE, Pose.POINT, features=object())
    b._set_phase(Phase.LIVE)
    assert not during(1, pointing), "no presentation"
    front.window = SHOW
    assert until(lambda: interface.presenting.on_this_screen)
    assert during(1, pointing)
    wait(50)
    assert spot.window.isVisible()
    assert spot.window.geometry() == spot.window.screen().geometry()
    assert not during(1, ControlStatus(SWIPE, Pose.POINT, features=object()))
    assert during(1, pointing)
    assert not during(1, ControlStatus(MOUSE)), "the hand has gone"
    assert during(1, pointing)
    b.setOption("spotlight", False)
    assert not spot.shown
    b.setOption("spotlight", True)
    assert during(1, pointing)
    front.window = EDITOR
    assert until(lambda: not spot.shown)
    wait(400)
    assert not spot.window.isVisible()
    assert not during(1, ControlStatus(SLEEPING, Pose.POINT, features=object()))


def test_the_lamp_shines_when_it_is_wanted_and_needed(interface):
    b, lamp = interface.backend, interface.lamp
    dark = {"needs_light": True, "brightness": 20.0}
    b._set_phase(Phase.LIVE)
    b.show(packet(ControlStatus(MOUSE), **dark))
    assert not b.lit
    b.setOption("lamp", True)
    assert b.lit
    wait(1500)
    assert [s.opacity() for s in lamp.edges.strips()].count(1.0) >= 2, "a side with the cursor near it steps back"
    b._set_phase(Phase.STOPPING)
    assert until(lambda: lamp.edges.shown is None)
