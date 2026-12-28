"""Zoom with two pinching hands."""

import json
import math
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from handmaker import POINT, make_hand
from test_gesture_control import FRAME_MS, ScriptedPoses
from test_mouse_control import RecordingKeys, RecordingPointer
from yeddin.application.gesture_control import ControlState, GestureController
from yeddin.core.settings import ControlSettings
from yeddin.domain.gestures import Pose
from yeddin.domain.hand import Handedness, TrackingResult
from yeddin.domain.ports import MouseButton

LEFT, RIGHT = Handedness.LEFT, Handedness.RIGHT


class Hands:
    """Both hands, ``apart`` image heights from each other. Each is pinched (True) or not, isn't there (None), or its
    fingertips are so many metres from each other."""

    def __init__(self, state=ControlState.MOUSE, *, pointer=None, **settings):
        self.pointer, self.keys, self.poses = pointer or RecordingPointer(), RecordingKeys(), ScriptedPoses()
        self.poses.pose = Pose.POINT
        self.control = GestureController(
            ControlSettings(sleep_after_s=60.0, **settings), self.pointer, self.keys, self.poses, None, mirrored=True
        )
        self.control.go_to(state)
        self.t_ms, self.apart, self.status = 0, 0.4, None
        self.show(1.0, mouse=False, other=False)

    def show(self, seconds, *, mouse, other, apart=None):
        frames = max(1, round(seconds * 1000 / FRAME_MS))
        steps = ((self.apart if apart is None else apart) / self.apart) ** (1 / frames)
        for _ in range(frames):
            self.t_ms += FRAME_MS
            self.apart *= steps
            hands = [self._hand(RIGHT, mouse, 0.5 + self.apart / 2), self._hand(LEFT, other, 0.5 - self.apart / 2)]
            self.status = self.control.update(TrackingResult(self.t_ms, tuple(h for h in hands if h), 5.0))
        return self.status

    def _hand(self, side, pinched, x):
        if pinched is None:
            return None
        gap = 0.004 if pinched is True else pinched
        pinch = "index" if pinched else None
        hand = make_hand(extended=POINT, pinch=pinch, pinch_gap=gap, handedness=side, image_xy=(x, 0.5))
        return replace(hand, touch=0.95 if pinched is True else 0.02)

    def did(self, kind):
        return [e[1:] for e in self.pointer.events if e[0] == kind]

    @property
    def zoomed(self):
        """In notches of the wheel."""
        return sum(units for (units,) in self.did("zoom")) / 120


@pytest.mark.parametrize("state", [ControlState.MOUSE, ControlState.SWIPE])
@pytest.mark.parametrize("late", ["mouse", "other", None])
@pytest.mark.parametrize("factor", [2.0, 0.5])
def test_hands_that_pinch_and_move_apart_or_together_zoom_and_do_nothing_else(state, late, factor):
    hands = Hands(state)
    hands.apart = 0.4 if factor > 1 else 0.8
    hands.show(0.5, mouse=False, other=False)
    for gap in (0.05, 0.03) if late else ():
        hands.show(0.033, mouse=late != "mouse" or gap, other=late != "other" or gap)
    hands.show(0.3, mouse=True, other=True)
    status = hands.show(1.0, mouse=True, other=True, apart=hands.apart * factor)
    assert (status.action, status.zooming) == ("Zoom in" if factor > 1 else "Zoom out", True)
    hands.show(0.3, mouse=True, other=True)
    assert hands.zoomed == pytest.approx(math.copysign(5, factor - 1), abs=0.5), "twice the size is five notches"
    assert not hands.show(1.0, mouse=False, other=False).zooming
    assert len(hands.did("zoom ends")) == 1
    assert not (hands.did("press"))
    assert not (hands.did("scroll"))
    assert not hands.keys.taps


def test_after_a_zoom_a_click_needs_a_new_pinch():
    hands = Hands()
    hands.show(0.5, mouse=True, other=True)
    hands.show(0.5, mouse=True, other=True, apart=0.8)
    hands.show(1.0, mouse=True, other=False)  # one hand has let go, the other not yet
    assert hands.did("zoom ends")
    assert not hands.did("press")
    hands.show(0.3, mouse=False, other=False)
    hands.show(0.2, mouse=True, other=False)
    assert hands.did("press") == [(MouseButton.LEFT,)]


def test_shaking_hands_do_not_zoom():
    hands = Hands()
    hands.show(0.3, mouse=True, other=True)
    for apart in (0.41, 0.395, 0.41, 0.4):
        hands.show(0.2, mouse=True, other=True, apart=apart)
    assert hands.zoomed == 0


@pytest.mark.parametrize("other", [None, False, True])
def test_whatever_the_other_hand_does_a_click_is_a_click_and_never_later(other):
    """One that has been pinched for long holds something."""

    def pressed_after(there):
        hands = Hands()
        hands.show(2.0, mouse=False, other=there)
        began = hands.t_ms
        while not hands.did("press") and hands.t_ms < began + 1000:
            hands.show(0.001, mouse=True, other=there)
        hands.show(0.5, mouse=True, other=there, apart=0.6)
        assert not hands.did("zoom")
        return hands.t_ms - began

    assert pressed_after(other) == pressed_after(None)


def test_a_click_waits_only_while_the_other_hand_closes():
    hands = Hands()
    hands.show(0.1, mouse=True, other=False)
    pressed = hands.did("press")
    hands.show(0.6, mouse=True, other=True)
    assert pressed
    assert not hands.zoomed
    hands.show(0.5, mouse=True, other=True, apart=0.8)
    assert hands.zoomed > 3, "the button was let go, and it zooms all the same"
    assert len(hands.did("release")) == 1


@pytest.mark.parametrize("lost", ["mouse", "other"])
def test_a_hand_that_is_lost_for_a_moment_goes_on_and_one_that_is_gone_ends_the_zoom(lost):
    hands = Hands()
    hands.show(0.5, mouse=True, other=True, apart=0.6)
    gone = {"mouse": True, "other": True, lost: None}
    hands.show(0.1, **gone)
    assert not hands.did("zoom ends")
    before = hands.zoomed
    hands.show(0.3, mouse=True, other=True, apart=0.8)
    assert hands.zoomed > before
    hands.show(0.5, **gone)
    assert len(hands.did("zoom ends")) == 1


@pytest.mark.parametrize("stop", [lambda c: c.close(), lambda c: c.go_to(ControlState.SLEEPING)])
def test_no_key_stays_pressed_when_yeddin_stops_or_sleeps(stop):
    hands = Hands()
    hands.show(0.5, mouse=True, other=True, apart=0.6)
    stop(hands.control)
    hands.control.update(TrackingResult(hands.t_ms + FRAME_MS, (), 5.0))
    assert len(hands.did("zoom ends")) == 1


# ----------------------------------------------------------------------------------------------- on a real desktop
@pytest.fixture(scope="module")
def desktop():
    if not os.environ.get("YEDDIN_DESKTOP_TESTS"):
        pytest.skip("moves the mouse; set YEDDIN_DESKTOP_TESTS=1 to run it")
    script = [sys.executable, str(Path(__file__).with_name("zoom_desktop.py"))]
    if sys.platform == "linux":
        script = ["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", *script]
    env = {k: v for k, v in os.environ.items() if k not in {"QT_QPA_PLATFORM", "QT_QUICK_BACKEND"}}
    ended = subprocess.run(script, capture_output=True, text=True, env=env, timeout=90, check=False)  # noqa: S603
    print(ended.stdout, ended.stderr[-3000:])
    assert ended.returncode == 0
    said = json.loads(ended.stdout.splitlines()[-1])
    if "refused" in said:
        pytest.skip(f"this Mac doesn't let the tests move the mouse: {said['refused']}")
    return said


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac zooms like its trackpad")
def test_programs_see_ctrl_and_the_wheel(desktop):
    assert desktop["in"] == [["ControlModifier and wheel", 120]] * 5
    assert desktop["out"] == [["ControlModifier and wheel", -120]] * 10
    assert desktop["wheel before it"] == desktop["wheel after it"] == [["wheel", 120]]


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac only")
def test_programs_on_a_mac_see_two_fingers_on_the_trackpad(desktop):
    for way, times in (("in", 2.0), ("out", 0.25)):
        values = [value for kind, value in desktop[way] if kind == "ZoomNativeGesture"]
        assert math.prod(1 + v for v in values) == pytest.approx(times, rel=0.02), desktop
    for when in ("wheel before it", "wheel after it"):
        assert {kind for kind, _ in desktop[when]} == {"wheel"}, desktop[when]


def test_a_camera_stall_ends_zoom_without_sending_the_jump():
    hands = Hands()
    assert hands.show(0.3, mouse=True, other=True).zooming
    hands.t_ms += 800
    hands.apart = 0.8
    assert not hands.show(0.2, mouse=True, other=True).zooming
    assert hands.did("zoom ends") == [()]
    assert not hands.did("zoom")
    assert not hands.did("press")
