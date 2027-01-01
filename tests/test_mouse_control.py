from dataclasses import replace

import numpy as np
import pytest

from handmaker import FIST, OPEN, POINT, make_hand
from yeddin.application.gesture_control import ControlState, GestureController
from yeddin.application.mouse_control import (
    map_to_region,
    region_in_image,
    view_region,
)
from yeddin.core.settings import ControlSettings
from yeddin.domain.geometry import knuckle_centre, seen_size
from yeddin.domain.gestures import RulePoseClassifier
from yeddin.domain.hand import Handedness, TrackingResult
from yeddin.domain.ports import MouseButton, SystemKey

FPS = 30


class RecordingPointer:
    aspect = 16 / 9

    def __init__(self):
        self.events = []

    def move_to(self, x, y, velocity=(0.0, 0.0)):
        self.events.append(("move", round(x, 3), round(y, 3)))

    def press(self, button):
        self.events.append(("press", button))

    def release(self, button):
        self.events.append(("release", button))

    def scroll(self, units):
        self.events.append(("scroll", units))

    def zoom(self, units):
        self.events.append(("zoom", units))

    def end_zoom(self):
        self.events.append(("zoom ends",))

    def close(self):
        pass

    def clicks(self):
        return [e for e in self.events if e[0] != "move"]

    def cursor(self):
        return next(e[1:] for e in reversed(self.events) if e[0] == "move")


class RecordingKeys:
    def __init__(self):
        self.taps = []

    def tap(self, key):
        self.taps.append(key)


class Harness:
    def __init__(self, *, enabled=True, mirrored=True, **settings):
        self.pointer = RecordingPointer()
        defaults = {"region_left": 0.2, "region_right": 0.8, "region_top": 0.1, "region_bottom": 0.9}
        self.settings = ControlSettings(
            enabled_on_start=enabled, wake_hold_s=0.5, sleep_after_s=1.0, **(defaults | settings)
        )
        self.keys = RecordingKeys()
        self.ctrl = GestureController(
            self.settings, self.pointer, self.keys, RulePoseClassifier(), None, mirrored=mirrored
        )
        self.t_ms = 0

    def feed(self, *hands, seconds=1 / FPS):
        status = None
        for _ in range(max(1, round(seconds * FPS))):
            self.t_ms += 1000 // FPS
            status = self.ctrl.update(TrackingResult(self.t_ms, hands, 5.0))
        return status

    def wake(self, side=Handedness.RIGHT):
        status = self.feed(make_hand(extended=OPEN, handedness=side), seconds=0.6)
        assert status.state is ControlState.MOUSE
        return status


def test_disabled_sends_nothing():
    h = Harness(enabled=False)
    status = h.feed(make_hand(extended=OPEN), seconds=2)
    assert status.state is ControlState.DISABLED
    assert h.pointer.events == []


def test_wake_requires_holding_an_open_palm():
    h = Harness()
    status = h.feed(make_hand(extended=OPEN), seconds=0.25)
    assert status.state is ControlState.SLEEPING
    assert 0.3 < status.hold_progress < 0.8
    assert h.feed(make_hand(extended=FIST), seconds=0.2).hold_progress == 0  # another pose resets the hold
    assert h.pointer.events == []
    h.wake()
    assert h.pointer.events == [], "an open palm holds the cursor still"
    h.feed(make_hand(extended=POINT))
    assert h.pointer.events, "pointing moves the cursor once awake"


def test_index_pinch_is_left_click_and_drag():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.2)
    h.feed(make_hand(extended=POINT, pinch="index", image_xy=(0.6, 0.5)), seconds=0.2)  # drag while held
    h.feed(make_hand(extended=POINT), seconds=0.1)
    assert h.pointer.clicks() == [("press", MouseButton.LEFT), ("release", MouseButton.LEFT)]


def test_a_click_is_counted_once_and_a_drag_never():
    """After a click, Yeddin looks for a text field."""
    h = Harness()
    h.wake()
    still, pinching = make_hand(extended=POINT), make_hand(extended=POINT, pinch="index")
    h.feed(still, seconds=0.5)
    assert h.feed(pinching, seconds=0.2).clicks == 0
    assert h.feed(still, seconds=1.0).clicks == 1
    h.feed(pinching, seconds=0.2)
    h.feed(make_hand(extended=POINT, pinch="index", image_xy=(0.6, 0.5)), seconds=0.4)
    assert h.feed(make_hand(extended=POINT, image_xy=(0.6, 0.5)), seconds=1.0).clicks == 1
    h.feed(make_hand(extended=POINT, pinch="middle", image_xy=(0.6, 0.5)), seconds=0.3)
    assert h.feed(make_hand(extended=POINT, image_xy=(0.6, 0.5)), seconds=0.5).clicks == 1


def test_a_tap_on_the_middle_finger_is_a_right_click():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT), seconds=0.5)
    aimed = h.pointer.cursor()
    assert h.feed(make_hand(extended=POINT, pinch="middle", image_xy=(0.52, 0.5)), seconds=0.3).button is None
    assert h.pointer.cursor() == pytest.approx(aimed, abs=1e-3), "the cursor waits while the thumb touches"
    assert h.feed(make_hand(extended=POINT, image_xy=(0.52, 0.5))).button is MouseButton.RIGHT, "as the thumb leaves"
    h.feed(make_hand(extended=POINT, image_xy=(0.52, 0.5)), seconds=0.1)
    assert h.pointer.clicks() == [("press", MouseButton.RIGHT), ("release", MouseButton.RIGHT)]


def test_a_hand_that_moves_on_with_the_thumb_on_the_middle_finger_does_not_right_click():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT), seconds=0.5)
    h.feed(make_hand(extended=POINT, pinch="middle"), seconds=0.2)
    h.feed(make_hand(extended=POINT, pinch="middle", image_xy=(0.65, 0.5)), seconds=0.5)
    h.feed(make_hand(extended=POINT, image_xy=(0.65, 0.5)), seconds=0.3)
    assert h.pointer.clicks() == []
    assert h.pointer.cursor()[0] > 0.7, "the cursor went with it"


def test_one_bad_frame_does_not_drop_what_is_dragged():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.2)
    h.feed(make_hand(extended=POINT))  # a single frame with the fingers apart
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.2)
    assert h.pointer.clicks() == [("press", MouseButton.LEFT)]


def test_a_trembling_hand_still_clicks_and_double_clicks():
    """Windows turns a press that moves 4 px into a drag, and wants a double click's presses 4 px apart at most."""
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5)), seconds=1)
    aimed = h.pointer.cursor()
    start = len(h.pointer.events)
    wobble = [(0.503, 0.498), (0.497, 0.503), (0.504, 0.501), (0.5, 0.496)]
    for _ in range(2):
        for xy in wobble:
            h.feed(make_hand(extended=POINT, pinch="index", image_xy=xy))
        for xy in wobble[:3]:
            h.feed(make_hand(extended=POINT, image_xy=xy))
    assert [e[0] for e in h.pointer.events[start:] if e[0] != "move"] == ["press", "release"] * 2
    press = h.pointer.events.index(("press", MouseButton.LEFT))
    where = {e[1:] for e in h.pointer.events[press - 1 :] if e[0] == "move"}
    assert all(p == pytest.approx(aimed, abs=1e-3) for p in where)


def test_a_slow_hand_moves_the_cursor_less_than_a_fast_one():
    travelled = {}
    for precision in (1.0, 0.5):
        h = Harness(precision=precision)
        h.wake()
        h.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5)), seconds=1)
        start = h.pointer.cursor()[1]
        for k in range(60):
            h.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5 + 0.03 * k / 60)))  # 0.015 image heights a second
        travelled[precision] = h.pointer.cursor()[1] - start
    assert travelled[0.5] == pytest.approx(travelled[1.0] / 2, rel=0.05)


def test_losing_the_hand_sleeps_and_releases():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.1)
    assert h.feed(seconds=0.5).state is ControlState.MOUSE  # short dropout is tolerated
    status = h.feed(seconds=0.7)
    assert status.state is ControlState.SLEEPING
    assert h.pointer.clicks() == [("press", MouseButton.LEFT), ("release", MouseButton.LEFT)]


def test_disabling_releases_held_button():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.1)
    h.ctrl.set_enabled(False)
    assert h.feed(make_hand(extended=POINT, pinch="index")).state is ControlState.DISABLED
    assert h.pointer.clicks()[-1] == ("release", MouseButton.LEFT)


def test_only_the_dominant_hand_controls():
    h = Harness(dominant_hand=Handedness.LEFT)
    status = h.feed(make_hand(extended=OPEN, handedness=Handedness.RIGHT), seconds=1)
    assert status.state is ControlState.SLEEPING
    assert h.pointer.events == []


def test_cursor_follows_hand_and_respects_mirroring():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, image_xy=(0.85, 0.5)), seconds=1)
    assert h.pointer.cursor()[0] > 0.99
    h.feed(make_hand(extended=POINT, image_xy=(0.1, 0.5)), seconds=1)
    assert h.pointer.cursor()[0] < 0.02

    unmirrored = Harness(mirrored=False)
    unmirrored.wake()
    unmirrored.feed(make_hand(extended=POINT, image_xy=(0.85, 0.5)), seconds=1)
    assert unmirrored.pointer.cursor()[0] < 0.02


def test_cursor_follows_the_knuckles_not_the_pinching_fingertip():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT), seconds=1)
    pointing = h.pointer.cursor()
    h.feed(make_hand(extended=frozenset({"thumb"})), seconds=1)  # same knuckles, index curled
    assert h.pointer.cursor() == pytest.approx(pointing, abs=1e-3)


def closing_pinch(h, start_xy, drift):
    """The fingers close over 5 frames while the hand drifts by ``drift`` (as measured on real pinches), and stay."""
    for k, gap in enumerate((0.06, 0.045, 0.03, 0.015, 0.004), start=1):
        xy = (start_xy[0] + drift[0] * k / 5, start_xy[1] + drift[1] * k / 5)
        h.feed(make_hand(extended=POINT, pinch="index", pinch_gap=gap, image_xy=xy))
    return h.feed(make_hand(extended=POINT, pinch="index", image_xy=xy), seconds=0.1)


def test_click_lands_where_the_user_pointed_before_pinching():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5)), seconds=1)
    aimed = h.pointer.cursor()
    status = closing_pinch(h, (0.5, 0.5), drift=(0.03, 0.03))
    assert status.button is MouseButton.LEFT
    press = h.pointer.events.index(("press", MouseButton.LEFT))
    assert h.pointer.events[press - 1][1:] == pytest.approx(aimed, abs=2e-3), "cursor moved back before pressing"


def test_drag_still_moves_after_rollback():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5)), seconds=1)
    closing_pinch(h, (0.5, 0.5), drift=(0.03, 0.0))
    at_press = h.pointer.cursor()
    h.feed(make_hand(extended=POINT, pinch="index", image_xy=(0.6, 0.5)), seconds=1)
    assert h.pointer.cursor()[0] > at_press[0] + 0.1
    assert h.pointer.clicks() == [("press", MouseButton.LEFT)]


def test_after_a_click_a_still_hand_never_moves_the_cursor_and_moving_catches_up():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5)), seconds=1)
    closing_pinch(h, (0.5, 0.5), drift=(0.04, 0.0))
    h.feed(make_hand(extended=POINT, image_xy=(0.54, 0.5)), seconds=0.3)  # release, hand stays
    after_click = h.pointer.cursor()
    h.feed(make_hand(extended=POINT, image_xy=(0.54, 0.5)), seconds=1)
    assert h.pointer.cursor() == pytest.approx(after_click, abs=2e-3), "no drift while the hand is still"

    h.feed(make_hand(extended=POINT, image_xy=(0.3, 0.5)), seconds=1)
    h.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5)), seconds=1)
    fresh = Harness()
    fresh.wake()
    fresh.feed(make_hand(extended=POINT, image_xy=(0.5, 0.5)), seconds=1)
    assert h.pointer.cursor() == pytest.approx(fresh.pointer.cursor(), abs=2e-3), "offset paid back by moving"


def test_close_releases_button():
    h = Harness()
    h.wake()
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.1)
    h.ctrl.close()
    assert h.pointer.clicks()[-1] == ("release", MouseButton.LEFT)


def test_region_mapping_mirrors_for_the_left_hand():
    s = ControlSettings(region_left=0.5, region_right=0.9, region_top=0.1, region_bottom=0.6)
    assert view_region(s) == (0.5, 0.1, 0.9, 0.6)
    assert map_to_region(0.7, 0.35, view_region(s)) == pytest.approx((0.5, 0.5))
    assert map_to_region(0.0, 1.0, view_region(s)) == (0.0, 1.0)
    left = ControlSettings(region_left=0.5, region_right=0.9, dominant_hand=Handedness.LEFT)
    assert view_region(left)[::2] == pytest.approx((0.1, 0.5))
    assert region_in_image(s, mirrored=True) == (0.5, 0.1, 0.9, 0.6)
    assert region_in_image(s, mirrored=False) == pytest.approx((0.1, 0.1, 0.5, 0.6))


def test_the_seen_size_says_how_far_away_a_hand_is_however_it_is_held():
    """A hand that points at the camera, or turns its edge to it, is as far away as before."""
    flat = make_hand()
    flat = replace(flat, world=flat.world * np.array((1, -1, 1), np.float32))  # y down, as the tracker gives it
    assert seen_size(flat) == pytest.approx(1, rel=0.01), "the test's hands are as large in the image as in metres"
    far = replace(flat, landmarks=flat.landmarks * 0.25)
    assert seen_size(far) == pytest.approx(0.25, rel=0.01)
    for axis in (0, 1):
        turned = np.deg2rad(70)
        world, image = flat.world.copy(), flat.landmarks.copy()
        world[:, 2] = flat.world[:, axis] * np.sin(turned)
        world[:, axis] *= np.cos(turned)
        image[:, axis] = 0.5 + (image[:, axis] - 0.5) * np.cos(turned)
        assert seen_size(replace(flat, world=world, landmarks=image)) == pytest.approx(1, rel=0.05)


def test_knuckle_centre_is_the_mean_of_the_four_knuckles():
    hand = make_hand(image_xy=(0.5, 0.5))
    assert knuckle_centre(hand) == pytest.approx((0.5 + (0.0 + 0.025 + 0.047 + 0.067) / 4, 0.5))


def test_invalid_rollback_is_rejected():
    with pytest.raises(ValueError, match="click_rollback_s"):
        ControlSettings(click_rollback_s=-1)


def test_holding_a_fist_mutes():
    h = Harness(mute_hold_s=1.0)
    h.wake()
    status = h.feed(make_hand(extended=FIST), seconds=0.6)
    assert h.keys.taps == []
    assert 0.3 < status.hold_progress < 0.7
    assert h.feed(make_hand(extended=FIST), seconds=0.6).state is ControlState.MOUSE
    assert h.keys.taps == [SystemKey.MUTE]


def test_a_short_fist_does_not_mute_and_resets():
    h = Harness(mute_hold_s=1.0)
    h.wake()
    h.feed(make_hand(extended=FIST), seconds=0.6)
    assert h.feed(make_hand(extended=POINT), seconds=0.2).hold_progress == 0
    h.feed(make_hand(extended=FIST), seconds=0.6)
    assert h.keys.taps == []


def test_fist_never_clicks_and_freezes_the_cursor():
    """A fist folds the thumb onto the index: it must not be taken for a pinch."""
    h = Harness(mute_hold_s=5.0)
    h.wake()
    h.feed(make_hand(extended=POINT), seconds=0.5)
    before = len(h.pointer.events)
    h.feed(make_hand(extended=FIST, pinch="index"))
    h.feed(make_hand(extended=FIST, pinch="index", image_xy=(0.3, 0.3)), seconds=1)  # moving fist
    assert h.pointer.events[before:] == []


def test_after_a_fist_a_click_needs_the_fingers_to_open_first():
    h = Harness(mute_hold_s=5.0)
    h.wake()
    h.feed(make_hand(extended=FIST, pinch="index"), seconds=0.3)
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.3)  # hand opens, thumb still on the index
    assert h.pointer.clicks() == []
    h.feed(make_hand(extended=POINT), seconds=0.2)
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.2)
    assert h.pointer.clicks() == [("press", MouseButton.LEFT)]


def test_fist_releases_a_drag():
    h = Harness(mute_hold_s=5.0)
    h.wake()
    h.feed(make_hand(extended=POINT, pinch="index"), seconds=0.3)
    h.feed(make_hand(extended=FIST), seconds=0.2)  # a fist once it is held (hold_grace_s), not one odd frame
    assert h.pointer.clicks() == [("press", MouseButton.LEFT), ("release", MouseButton.LEFT)]
