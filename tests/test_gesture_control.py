"""The modes and what each gesture does in them (yeddin.application.gesture_control), with a pose classifier and a
swipe source whose answers the test chooses."""

import math
from dataclasses import replace

import pytest

from handmaker import POINT, make_hand
from test_mouse_control import RecordingKeys, RecordingPointer
from yeddin.application.gesture_control import NOTCH, ControlState, GestureController
from yeddin.application.gesture_recognition import Recognition
from yeddin.application.speed import Speed
from yeddin.core.settings import ControlSettings
from yeddin.domain.gestures import Pose, PoseReading
from yeddin.domain.hand import TrackingResult
from yeddin.domain.ports import SystemKey

FRAME_MS = 33


class ScriptedPoses:
    """Names whatever pose the test set; ``sure``: with a probability, as the model does."""

    def __init__(self):
        self.pose = Pose.NONE
        self.sure = False

    def read(self, hand, features):
        return (
            PoseReading(self.pose, {Pose.PINCH_INDEX: 0.02, self.pose: 0.95}) if self.sure else PoseReading(self.pose)
        )


class ScriptedSwipes:
    """Returns the swipes the test queued, one per frame; counts resets."""

    def __init__(self):
        self.queue = []
        self.resets = 0
        self.frames = 0

    def update(self, t_ms, hand):
        self.frames += 1
        return self.queue.pop(0) if self.queue else None

    def reset(self):
        self.resets += 1


class Rig:
    def __init__(self, *, pointer=None, keys=None, **settings):
        self.pointer, self.keys = pointer or RecordingPointer(), keys or RecordingKeys()
        self.poses, self.swipes = ScriptedPoses(), ScriptedSwipes()
        defaults = {
            "enabled_on_start": True,
            "wake_hold_s": 0.5,
            "switch_hold_s": 0.5,
            "mute_hold_s": 0.5,
            "sleep_hold_s": 1.0,
            "sleep_after_s": 1.0,
        }
        self.ctrl = GestureController(
            ControlSettings(**(defaults | settings)), self.pointer, self.keys, self.poses, self.swipes, mirrored=True
        )
        self.t_ms = 0
        self.x = self.y = 0.5

    def hold(self, pose, seconds, *, dy=0.0, dx=0.0, hand=True, pinch=None, gap=0.004, touch=None):
        """``pose`` for ``seconds``; the hand moves (``dx``, ``dy``) (image heights) over that time.
        ``pinch``: the thumb is ``gap`` metres beside that fingertip. ``touch``: what the picture shows of it."""
        self.poses.pose = pose
        frames = max(1, round(seconds * 1000 / FRAME_MS))
        status = None
        for _ in range(frames):
            self.t_ms += FRAME_MS
            self.x += dx / frames
            self.y += dy / frames
            seen = make_hand(extended=POINT, pinch=pinch, pinch_gap=gap, image_xy=(self.x, self.y))
            hands = (replace(seen, touch=touch),) if hand else ()
            status = self.ctrl.update(TrackingResult(self.t_ms, hands, 5.0))
            self.after(status)
        return status

    def after(self, status):
        """Called with every frame's status, for those who follow along."""

    def gone(self, seconds):
        return self.hold(Pose.NONE, seconds, hand=False)

    def to_mouse(self):
        assert self.hold(Pose.OPEN_PALM, 0.6).state is ControlState.MOUSE
        self.hold(Pose.POINT, 0.3)

    def to_swipe(self):
        self.to_mouse()
        assert self.hold(Pose.OPEN_PALM, 0.6).state is ControlState.SWIPE
        self.hold(Pose.POINT, 0.3)

    def scrolls(self):
        return [e[1] for e in self.pointer.events if e[0] == "scroll"]


def test_an_open_palm_wakes_then_switches_between_mouse_and_swipe():
    rig = Rig()
    assert rig.hold(Pose.OPEN_PALM, 0.3).hold_goal is ControlState.MOUSE
    assert rig.hold(Pose.OPEN_PALM, 0.3).state is ControlState.MOUSE
    assert rig.hold(Pose.OPEN_PALM, 1.5).state is ControlState.MOUSE  # the same hold doesn't switch twice
    rig.hold(Pose.POINT, 0.3)
    status = rig.hold(Pose.OPEN_PALM, 0.3)
    assert (status.state, status.hold_goal) == (ControlState.MOUSE, ControlState.SWIPE)
    assert rig.hold(Pose.OPEN_PALM, 0.3).state is ControlState.SWIPE
    rig.hold(Pose.POINT, 0.3)
    assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.MOUSE


def test_switching_needs_a_still_palm_and_a_longer_hold_than_waking():
    rig = Rig(wake_hold_s=0.5, switch_hold_s=1.2, switch_max_speed=0.5)
    assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.MOUSE  # waking: the short hold
    rig.hold(Pose.POINT, 0.3)
    assert rig.hold(Pose.OPEN_PALM, 0.9).state is ControlState.MOUSE
    rig.hold(Pose.POINT, 0.3)
    # An open hand moving (about 1.1 palm lengths per second here) never switches, however long it is held.
    for _ in range(4):
        assert rig.hold(Pose.OPEN_PALM, 0.5, dy=0.06).state is ControlState.MOUSE
        assert rig.hold(Pose.OPEN_PALM, 0.5, dy=-0.06).state is ControlState.MOUSE
    # Held still: the speed covers the last 0.3 s, so the hold starts about 0.3 s after the hand stops.
    assert rig.hold(Pose.OPEN_PALM, 1.0).state is ControlState.MOUSE
    assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.SWIPE


def test_an_open_palm_kept_up_after_the_switch_puts_either_mode_to_sleep():
    for enter, other in (("to_mouse", ControlState.SWIPE), ("to_swipe", ControlState.MOUSE)):
        rig = Rig()
        getattr(rig, enter)()
        assert rig.hold(Pose.OPEN_PALM, 0.6).state is other
        status = rig.hold(Pose.OPEN_PALM, 0.3)
        assert (status.state, status.hold_progress) == (other, 0.0), "nothing to see yet: this is only a switch"
        status = rig.hold(Pose.OPEN_PALM, 0.4)
        assert (status.hold_goal, 0 < status.hold_progress < 1) == (ControlState.SLEEPING, True)
        assert rig.hold(Pose.OPEN_PALM, 0.3).state is ControlState.SLEEPING
        assert rig.hold(Pose.OPEN_PALM, 2.0).state is ControlState.SLEEPING, "the same palm doesn't wake it again"
        rig.hold(Pose.POINT, 0.3)
        assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.MOUSE


def test_whoever_speaks_may_lower_the_hand_or_rest_it():
    rig = Rig()
    rig.to_mouse()
    rig.ctrl.set_speaking(True)
    assert rig.gone(60).state is ControlState.MOUSE
    assert rig.hold(Pose.OPEN_PALM, 5.0).state is ControlState.MOUSE
    assert rig.gone(5.0).state is ControlState.MOUSE
    rig.ctrl.set_speaking(False)
    assert rig.gone(0.9).state is ControlState.MOUSE, "from then on, there is as much time as ever"
    assert rig.gone(0.3).state is ControlState.SLEEPING

    rig = Rig()
    rig.to_mouse()
    rig.ctrl.set_speaking(True)
    rig.hold(Pose.OPEN_PALM, 3.0)
    rig.ctrl.set_speaking(False)
    assert rig.hold(Pose.OPEN_PALM, 3.0).state is ControlState.MOUSE, "a hand at rest doesn't act once it is quiet"
    rig.hold(Pose.POINT, 0.3)
    assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.SWIPE


def test_speaking_changes_nothing_in_the_other_modes():
    rig = Rig()
    rig.ctrl.set_speaking(True)  # the keyboard from the menu can be used with the mouse while Yeddin sleeps
    assert rig.gone(3.0).state is ControlState.SLEEPING
    rig.to_mouse()
    rig.ctrl.set_speaking(False)
    assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.SWIPE
    rig.ctrl.set_speaking(True)
    rig.hold(Pose.POINT, 0.3)
    assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.MOUSE


def test_the_palm_that_wakes_does_not_go_on_to_sleep():
    rig = Rig()
    assert rig.hold(Pose.OPEN_PALM, 5.0).state is ControlState.MOUSE


def test_a_fist_held_still_mutes_once_in_both_modes():
    for enter in ("to_mouse", "to_swipe"):
        rig = Rig()
        getattr(rig, enter)()
        status = rig.hold(Pose.FIST, 0.3)
        assert status.hold_goal is SystemKey.MUTE
        assert rig.keys.taps == []
        assert rig.hold(Pose.FIST, 0.3).action == "Mute"
        rig.hold(Pose.FIST, 2.0)
        assert rig.keys.taps == [SystemKey.MUTE], "once, however long it is held"
        rig.hold(Pose.POINT, 0.3)
        rig.hold(Pose.FIST, 0.6)
        assert rig.keys.taps == [SystemKey.MUTE] * 2, "and the next fist brings the sound back"


def test_a_fist_that_moves_does_not_mute():
    rig = Rig()
    rig.to_mouse()
    for _ in range(4):
        rig.hold(Pose.FIST, 0.5, dy=0.06)
        rig.hold(Pose.FIST, 0.5, dy=-0.06)
    assert rig.keys.taps == []
    rig.hold(Pose.FIST, 1.0)
    assert rig.keys.taps == [SystemKey.MUTE]


def test_a_finger_flicked_down_that_looks_like_a_fist_does_not_mute():
    rig = Rig()
    rig.to_swipe()
    for _ in range(3):
        rig.swipes.queue.append(Recognition("swipe_down", 0.99))
        rig.hold(Pose.POINT, 0.2)
        rig.hold(Pose.FIST, 0.9)
    assert SystemKey.MUTE not in rig.keys.taps
    rig.hold(Pose.FIST, 1.0)
    assert rig.keys.taps.count(SystemKey.MUTE) == 1, "a fist that is held on still does"


def test_asleep_a_fist_does_nothing():
    rig = Rig()
    assert rig.hold(Pose.FIST, 2.0).state is ControlState.SLEEPING
    assert rig.keys.taps == []


def test_a_quick_pinch_in_swipe_mode_plays_or_pauses():
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, 0.2, pinch="index")
    assert rig.keys.taps == [], "it may still become a pull"
    rig.hold(Pose.POINT, 0.2)
    assert rig.keys.taps == [], "the hand may be setting off for a swipe"
    assert rig.hold(Pose.POINT, 0.2).action == "Play, pause"
    assert rig.keys.taps == [SystemKey.PLAY_PAUSE]
    assert rig.scrolls() == []


def test_a_quick_pinch_from_the_front_plays_or_pauses():
    """There the open fingers are only 0.32 palm lengths apart, and the touching ones may look 0.22 apart."""
    rig = Rig()
    rig.to_swipe()
    rig.poses.sure = True
    rig.hold(Pose.POINT, 0.5, pinch="index", gap=0.029)
    rig.hold(Pose.PINCH_INDEX, 0.15, pinch="index", gap=0.0195)
    rig.hold(Pose.POINT, 0.5, pinch="index", gap=0.029)
    assert rig.keys.taps == [SystemKey.PLAY_PAUSE]


@pytest.mark.parametrize(("shown", "taps"), [(0.95, [SystemKey.PLAY_PAUSE]), (0.2, [])])
def test_the_picture_decides_whether_a_quick_pinch_plays_or_pauses(shown, taps):
    """The fingertips come as near to each other either way: only the picture shows that they meet."""
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.POINT, 0.5, pinch="index", gap=0.05, touch=0.05)
    rig.hold(Pose.POINT, 0.15, pinch="index", gap=0.02, touch=shown)
    rig.hold(Pose.POINT, 0.5, pinch="index", gap=0.05, touch=0.05)
    assert rig.keys.taps == taps


@pytest.mark.parametrize(("frame_s", "allowed"), [(1 / 30, 1.06), (0.1, 1.15)])
def test_no_click_begins_while_the_points_slip_off_the_hand(frame_s, allowed):
    """MediaPipe sometimes sees a hand in a sleeve: then its size jumps from picture to picture."""

    def pace(growth):
        speed, now = Speed(0.12, 2, firm=True), 0.0
        for scale in (1.0, 1.0, growth):
            now += frame_s
            speed.update(now, make_hand(scale=scale), (0.5, 0.5))
        return speed.now

    assert pace(allowed) < 0.1
    assert pace(1 / allowed) < 0.1
    assert pace(1.25) == math.inf


def test_two_quick_pinches_in_a_row_play_or_pause_once():
    rig = Rig()
    rig.to_swipe()
    rig.poses.sure = True
    for _ in range(2):
        rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index")
        rig.hold(Pose.POINT, 0.13)
    rig.hold(Pose.POINT, 0.4)
    assert rig.keys.taps == [SystemKey.PLAY_PAUSE]


def test_one_frame_that_looks_like_a_fist_does_not_spoil_the_next_quick_pinch():
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.FIST, 0.033, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 0.15, pinch="index")
    rig.hold(Pose.POINT, 0.5)
    assert rig.keys.taps == [SystemKey.PLAY_PAUSE]


def test_what_is_not_a_quick_pinch():
    def taps(
        prepare=lambda rig: None,
        *,
        pose=Pose.PINCH_INDEX,
        seconds=0.2,
        dx=0.0,
        gap=0.004,
        then=lambda rig: None,
        **settings,
    ):
        rig = Rig(**settings)
        rig.to_swipe()
        prepare(rig)
        before = len(rig.keys.taps)
        rig.hold(pose, seconds, pinch="index", dx=dx, gap=gap)
        then(rig)
        rig.hold(Pose.POINT, 0.6)
        return rig.keys.taps[before:]

    def swiped(rig):
        rig.swipes.queue.append(Recognition("swipe_up", 0.99))
        rig.hold(Pose.POINT, 0.1)

    def swipes_at_once(rig):
        rig.hold(Pose.POINT, 0.1)
        swiped(rig)

    def page_runs(rig):
        rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index")
        rig.hold(Pose.PINCH_INDEX, 0.4, dy=-0.25, pinch="index")
        rig.hold(Pose.POINT, 0.1)

    def flicked_unseen(rig):  # a flick that didn't count as a swipe
        rig.hold(Pose.POINT, 0.2, dx=0.2)
        rig.hold(Pose.POINT, 0.2)

    def flicked_and_rested(rig):
        flicked_unseen(rig)
        rig.hold(Pose.POINT, 0.8)

    def near_all_along(rig):
        rig.hold(Pose.POINT, 1.0, pinch="index", gap=0.025)

    assert taps() == [SystemKey.PLAY_PAUSE]
    assert taps(seconds=0.8) == [], "held"
    assert taps(dx=0.06) == [], "moved"
    assert taps(flicked_unseen) == [], "the thumb brushed the finger at the end of a flick"
    assert taps(flicked_and_rested) == [SystemKey.PLAY_PAUSE]
    assert taps(seconds=0.033) == [], "one frame"
    assert taps(pose=Pose.POINT) == [], "the thumb rests near the index, and the model says it points"
    assert taps(gap=0.025) == [], "the thumb came near the index finger, but never touched it"
    assert taps(near_all_along) == [], "the thumb was near the index finger all along"
    assert taps(then=lambda rig: rig.gone(0.2)) == [], "the hand left while pinching"
    assert taps(then=lambda rig: rig.hold(Pose.POINT, 0.15, dx=0.1)) == [], "the hand set off"
    assert taps(then=swipes_at_once) == [], "it was the start of a swipe"
    assert taps(swiped) == [], "the hand comes back after a swipe"
    assert taps(page_runs) == [], "it stops the page, as a finger does"
    assert taps(swipes_for="slides") == [], "people pinch the air while they talk"


def test_going_to_a_mode_without_a_gesture():
    rig = Rig()
    rig.ctrl.go_to(ControlState.SWIPE)
    assert rig.hold(Pose.POINT, 0.1).state is ControlState.SWIPE
    rig.hold(Pose.OPEN_PALM, 0.3)
    rig.ctrl.go_to(ControlState.MOUSE)
    assert rig.hold(Pose.OPEN_PALM, 1.0).state is ControlState.MOUSE, "a palm that was up already doesn't count"


def test_one_odd_frame_does_not_break_a_hold():
    rig = Rig()
    rig.hold(Pose.OPEN_PALM, 0.25)
    rig.hold(Pose.FIST, FRAME_MS / 1000)  # the model names one frame wrong
    assert rig.hold(Pose.OPEN_PALM, 0.25).state is ControlState.MOUSE


def test_swipe_mode_keeps_the_cursor_still_and_survives_the_hand_leaving():
    rig = Rig()
    rig.to_swipe()
    before = list(rig.pointer.events)
    rig.hold(Pose.POINT, 1.0, dy=0.2)
    rig.hold(Pose.PINCH_INDEX, 0.3)
    assert rig.pointer.events == before  # no cursor move, no click
    assert rig.gone(3.0).state is ControlState.SWIPE
    rig = Rig()
    rig.to_mouse()
    assert rig.gone(1.2).state is ControlState.SLEEPING  # mouse mode still sleeps without a hand


def test_swipes_act_only_in_swipe_mode_like_a_phone():
    rig = Rig()
    rig.to_mouse()
    frames_in_mouse_mode = rig.swipes.frames
    rig.hold(Pose.POINT, 0.5)
    assert rig.swipes.frames == frames_in_mouse_mode == 0  # the swipe model doesn't even run in mouse mode
    rig.hold(Pose.POINT, 0.3)
    assert rig.hold(Pose.OPEN_PALM, 0.6).state is ControlState.SWIPE
    assert rig.swipes.resets == 1  # a fresh start: nothing seen in mouse mode counts
    for label in ("swipe_up", "swipe_down", "swipe_left", "swipe_right"):
        rig.swipes.queue.append(Recognition(label, 0.99))
        status = rig.hold(Pose.POINT, 0.1)
    assert rig.scrolls() == [-3 * NOTCH, 3 * NOTCH]  # swipe up = next, as on a phone
    assert rig.keys.taps == [SystemKey.PREVIOUS_TRACK, SystemKey.NEXT_TRACK]
    assert status.action == "Next track"

    scroll_bar = Rig(natural_scroll=False, swipe_notches=1)
    scroll_bar.to_swipe()
    scroll_bar.swipes.queue.append(Recognition("swipe_up", 0.99))
    scroll_bar.hold(Pose.POINT, 0.1)
    assert scroll_bar.scrolls() == [NOTCH]
    assert scroll_bar.keys.taps == []


def test_with_slides_every_swipe_turns_one_page():
    rig = Rig(swipes_for="slides")
    rig.to_swipe()
    for label in ("swipe_up", "swipe_down", "swipe_left", "swipe_right"):
        rig.swipes.queue.append(Recognition(label, 0.99))
        status = rig.hold(Pose.POINT, 0.1)
    assert rig.scrolls() == []  # one key, so one slide
    assert rig.keys.taps == [
        SystemKey.NEXT_PAGE, SystemKey.PREVIOUS_PAGE, SystemKey.PREVIOUS_PAGE, SystemKey.NEXT_PAGE,
    ]  # fmt: skip
    assert status.action == "Next"
    rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 0.3, dx=0.15, dy=0.02, pinch="index")
    rig.hold(Pose.POINT, 0.2)
    assert rig.keys.taps[4:] == [SystemKey.NEXT_PAGE]


def test_slides_turn_by_themselves_during_a_presentation():
    def taps(presenting, **settings):
        rig = Rig(**settings)
        rig.ctrl.set_presenting(presenting)
        rig.to_swipe()
        rig.swipes.queue.append(Recognition("swipe_right", 0.99))
        status = rig.hold(Pose.POINT, 0.1)
        return rig.keys.taps, status.slides

    assert taps(presenting=True) == ([SystemKey.NEXT_PAGE], True)
    assert taps(presenting=False) == ([SystemKey.NEXT_TRACK], False)
    assert taps(presenting=True, swipes_for="videos") == ([SystemKey.NEXT_TRACK], False)
    assert taps(presenting=False, swipes_for="slides") == ([SystemKey.NEXT_PAGE], True)


def pulled(*moves, **settings):
    """(seconds, image heights to the right) of each part of the pull; what was pressed, and when."""
    rig = Rig(**settings)
    rig.to_swipe()
    pressed, began = [], rig.t_ms
    rig.after = lambda _: pressed.extend(((rig.t_ms - began) / 1000, key) for key in rig.keys.taps[len(pressed) :])
    for seconds, dx in moves:
        rig.hold(Pose.PINCH_INDEX, seconds, dx=dx, pinch="index")
    rig.hold(Pose.POINT, 0.5)
    assert rig.scrolls() == []
    return pressed


def keys(pressed):
    return [key for _, key in pressed]


ON, BACK = SystemKey.FORWARD, SystemKey.BACK


@pytest.mark.parametrize("pull_s", [0.15, 0.3, 1.0])
def test_a_pinch_pulled_sideways_and_held_there_goes_on_through_the_video(pull_s):
    """However fast it was pulled. It stops when the fingers open."""
    for dx, key in ((0.07, ON), (-0.07, BACK)):
        pressed = pulled((0.1, 0.0), (pull_s, dx), (4.0, 0.0))
        assert {*keys(pressed)} == {key}
        assert pressed[0][0] < 0.1 + pull_s + 0.4, "it begins soon after the hand has stopped"
        assert 7 <= len(pressed) <= 14
        assert 3.5 < pressed[-1][0] < 0.1 + pull_s + 4.05, "up to the end"


@pytest.mark.parametrize(("swiped", "expected"), [(False, {ON}), (True, {SystemKey.NEXT_TRACK})])
def test_a_pull_counts_from_where_the_fingers_met(swiped, expected):
    """They meet while the hand already flies to the side, too fast for a pinch. A swipe on that way was one."""
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.POINT, 0.5, pinch="index", gap=0.05, touch=0.05)
    rig.hold(Pose.POINT, 0.1, dx=0.06, pinch="index", gap=0.05, touch=0.05)
    rig.hold(Pose.PINCH_INDEX, 0.15, dx=0.09, pinch="index", touch=0.98)
    assert rig.keys.taps == []
    if swiped:
        rig.swipes.queue.append(Recognition("swipe_right", 0.99))
    rig.hold(Pose.PINCH_INDEX, 2.0, pinch="index", touch=0.98)
    assert {*rig.keys.taps} == expected


def test_the_farther_out_the_faster():
    a_little, far = (len(pulled((0.1, 0.0), (0.5, dx), (4.0, 0.0))) for dx in (0.045, 0.2))
    assert far > 1.5 * a_little


def test_back_in_the_middle_it_pauses_and_beyond_it_goes_the_other_way():
    out, middle, over = (0.5, 0.08), (0.5, -0.08), (0.5, -0.08)
    stay = (2.0, 0.0)
    assert {*keys(pulled((0.1, 0.0), out, stay, middle, stay))} == {ON}
    pressed = pulled((0.1, 0.0), out, stay, middle, stay, over, stay)
    assert keys(pressed) == sorted(keys(pressed), key=[ON, BACK].index), "first on, then back"
    assert {*keys(pressed)} == {ON, BACK}
    last, first = max(t for t, key in pressed if key is ON), min(t for t, key in pressed if key is BACK)
    assert first - last > 1.8, "nothing meanwhile"


def test_it_goes_on_when_the_fingers_only_seemed_to_open():
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 0.3, dx=0.08, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 1.5, pinch="index")
    for apart, goes_on in ((0.15, True), (0.8, False)):
        rig.hold(Pose.POINT, apart)
        rig.keys.taps.clear()
        rig.hold(Pose.PINCH_INDEX, 1.5, pinch="index")
        assert ({*rig.keys.taps} == {ON}) is goes_on, apart


@pytest.mark.parametrize("sure", [False, True])
@pytest.mark.parametrize(("touch", "doubt"), [(None, None), (0.95, 0.3)])
def test_a_pinch_that_comes_to_look_like_a_fist_is_still_a_pinch(sure, touch, doubt):
    """Turned to the camera or bent at the wrist, it does. What it holds stays held, and nothing mutes."""
    rig = Rig()
    rig.poses.sure = sure
    rig.to_swipe()
    rig.hold(Pose.POINT, 0.3, pinch="index", gap=0.05, touch=touch and 0.05)
    rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index", touch=touch)
    rig.hold(Pose.PINCH_INDEX, 0.3, dx=0.08, pinch="index", touch=touch)
    rig.hold(Pose.PINCH_INDEX, 1.0, pinch="index", touch=touch)
    rig.keys.taps.clear()
    assert rig.hold(Pose.FIST, 3.0, touch=doubt).pose is Pose.PINCH_INDEX
    assert {*rig.keys.taps} == {ON}
    assert len(rig.keys.taps) >= 5, "up to the end"
    rig.hold(Pose.POINT, 0.5, touch=touch and 0.05)
    rig.keys.taps.clear()
    rig.hold(Pose.FIST, 0.8, touch=doubt)
    assert rig.keys.taps == [SystemKey.MUTE], "the fingers have opened: now it is a fist"


def test_a_drag_goes_on_while_its_pinch_looks_like_a_fist():
    rig = Rig()
    rig.to_mouse()
    rig.hold(Pose.POINT, 0.3, pinch="index", gap=0.05, touch=0.05)
    button = rig.hold(Pose.PINCH_INDEX, 0.5, pinch="index", touch=0.95).button
    assert button is not None
    assert rig.hold(Pose.FIST, 1.5, dx=0.1, touch=0.3).button is button
    assert rig.hold(Pose.POINT, 0.5, touch=0.05).button is None
    assert rig.keys.taps == []
    assert [e[0] for e in rig.pointer.events if e[0] in ("press", "release")] == ["press", "release"]


@pytest.mark.parametrize("enter", ["to_mouse", "to_swipe"])
@pytest.mark.parametrize("before", [[(Pose.PINCH_INDEX, 0.2)], [(Pose.PINCH_INDEX, 1.0), (Pose.POINT, 0.15)]])
def test_a_fist_mutes_after_a_moment_of_pinching_or_once_the_fingers_opened(enter, before):
    """Closing the hand passes through something like a pinch."""
    rig = Rig()
    getattr(rig, enter)()
    for pose, seconds in before:
        rig.hold(pose, seconds)
    rig.hold(Pose.FIST, 0.8)
    assert rig.keys.taps == [SystemKey.MUTE]


def test_a_hand_that_was_away_can_come_back_as_a_fist():
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, 1.0)
    rig.gone(0.5)
    rig.hold(Pose.FIST, 0.8)
    assert rig.keys.taps == [SystemKey.MUTE]


def test_one_odd_picture_of_a_fist_ends_nothing_in_a_pinch_that_scrolled():
    """It is skipped over, and the page moves on with the hand."""
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, 0.5, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 0.3, dy=-0.05, pinch="index")
    rig.hold(Pose.FIST, 0.03, pinch="index")
    before = sum(rig.scrolls())
    rig.hold(Pose.PINCH_INDEX, 0.5, dy=-0.1, pinch="index")
    assert sum(rig.scrolls()) < before - 50


@pytest.mark.parametrize(("pulled", "expected"), [(0.03, set()), (0.2, {SystemKey.FORWARD})])
def test_a_pull_seen_only_as_a_fist_counts_if_it_went_far(pulled, expected):
    """A hand at rest also drifts a little while it looks like one."""
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.POINT, 0.3, pinch="index", gap=0.05, touch=0.05)
    rig.hold(Pose.PINCH_INDEX, 0.5, pinch="index", touch=0.95)
    rig.hold(Pose.FIST, 0.5, dx=pulled, pinch="index", touch=0.4)
    rig.hold(Pose.PINCH_INDEX, 1.5, pinch="index", touch=0.95)
    assert {*rig.keys.taps} == expected


def test_a_hand_that_leaves_while_it_looks_like_a_fist_changes_no_track():
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.POINT, 0.3, pinch="index", gap=0.05, touch=0.05)
    rig.hold(Pose.PINCH_INDEX, 0.5, pinch="index", touch=0.95)
    rig.hold(Pose.FIST, 0.3, dx=-0.1, pinch="index", touch=0.4)
    rig.hold(Pose.PINCH_INDEX, 0.07, dx=-0.03, pinch="index", touch=0.95)
    rig.hold(Pose.POINT, 1.0, touch=0.05)
    assert rig.keys.taps == []


def test_what_is_taken_for_a_pinch_never_begins_one():
    """Named a pinch, but the fingers never touched."""
    rig = Rig()
    rig.to_mouse()
    rig.hold(Pose.PINCH_INDEX, 0.5, pinch="index", gap=0.05, touch=0.05)
    assert rig.hold(Pose.FIST, 1.5, pinch="index", gap=0.05, touch=0.05).button is None
    assert not [e for e in rig.pointer.events if e[0] == "press"]


def test_a_page_that_was_scrolled_doesnt_become_a_video():
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 0.5, dy=-0.1, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 0.5, dy=0.1, dx=0.06, pinch="index")
    rig.hold(Pose.PINCH_INDEX, 1.0, pinch="index")
    assert rig.scrolls()
    assert rig.keys.taps == []


def test_a_very_slow_pull_goes_on_while_it_still_moves():
    pressed = pulled((0.5, 0.0), (2.0, 0.13))
    assert {*keys(pressed)} == {ON}
    assert pressed[0][0] < 1.5


def test_a_flick_still_changes_the_track():
    next_, previous = SystemKey.NEXT_TRACK, SystemKey.PREVIOUS_TRACK
    assert keys(pulled((0.1, 0.0), (0.2, 0.15))) == [next_]
    assert keys(pulled((0.1, 0.0), (0.2, -0.15))) == [previous]
    assert keys(pulled((0.5, 0.0), (0.2, 0.15))) == [next_], "after a rest"
    assert keys(pulled((0.8, 0.0), (0.2, 0.04), (0.15, 0.1))) == [next_], "after a rest, and slow to begin with"
    assert keys(pulled((0.5, 0.0), (0.5, 0.02))) == [], "it hardly moved"
    assert keys(pulled((0.5, 0.0), (1.0, 0.13), swipes_for="slides")) == [SystemKey.NEXT_PAGE], "as before"


def test_thumbs_change_the_volume_while_held_in_both_modes():
    rig = Rig(volume_hold_s=0.3, volume_repeat_s=0.25)
    rig.hold(Pose.THUMBS_UP, 1.0)
    assert rig.keys.taps == []  # asleep: nothing
    rig.to_mouse()
    rig.hold(Pose.THUMBS_UP, 0.25)
    assert rig.keys.taps == []
    rig.hold(Pose.THUMBS_UP, 0.6)  # 0.85 s held: steps at 0.3, 0.55, 0.8
    assert rig.keys.taps == [SystemKey.VOLUME_UP] * 3
    rig.hold(Pose.POINT, 0.3)
    rig.hold(Pose.OPEN_PALM, 0.6)
    rig.hold(Pose.THUMBS_DOWN, 0.4)
    assert rig.keys.taps[3:] == [SystemKey.VOLUME_DOWN]


def test_a_v_sign_scrolls_with_the_hand_and_holds_the_cursor():
    rig = Rig(scroll_start_s=0.2, scroll_gain=1000.0)
    rig.to_mouse()
    moves = len([e for e in rig.pointer.events if e[0] == "move"])
    rig.hold(Pose.TWO_FINGERS, 0.2)  # settling into the pose: no scroll
    assert rig.scrolls() == []
    rig.hold(Pose.TWO_FINGERS, 1.0, dy=-0.2)  # hand up 0.2 image heights
    assert sum(rig.scrolls()) == pytest.approx(-200, abs=40)  # natural: scroll down; the filter lags a little
    assert all(s < 0 for s in rig.scrolls())
    assert len([e for e in rig.pointer.events if e[0] == "move"]) == moves  # the cursor didn't move
    rig.hold(Pose.TWO_FINGERS, 1.0, dy=0.2)
    assert rig.scrolls()[-1] > 0

    scroll_bar = Rig(scroll_start_s=0.0, scroll_gain=1000.0, natural_scroll=False)
    scroll_bar.to_mouse()
    scroll_bar.hold(Pose.TWO_FINGERS, 1.0, dy=-0.2)
    assert sum(scroll_bar.scrolls()) > 0


def test_the_cursor_goes_on_from_where_it_was_after_a_scroll():
    rig = Rig()
    rig.to_mouse()
    rig.hold(Pose.POINT, 1.0)
    before = rig.pointer.cursor()
    rig.hold(Pose.TWO_FINGERS, 1.0, dy=-0.2)
    rig.hold(Pose.POINT, 0.3)
    assert rig.pointer.cursor() == pytest.approx(before, abs=5e-3), "scrolling moved the hand, not the cursor"


def test_in_swipe_mode_a_pinch_drags_the_page_and_swipes_wait():
    rig = Rig(scroll_gain=1000.0, swipes_for="slides")
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, 0.2, pinch="index")
    rig.swipes.queue.append(Recognition("swipe_up", 0.99))  # the same movement also looks like a swipe
    status = rig.hold(Pose.PINCH_INDEX, 1.0, dy=-0.2, pinch="index")
    dragged = sum(rig.scrolls())
    assert dragged == pytest.approx(-190, abs=50)
    assert status.action == "Scrolling"
    rig.hold(Pose.PINCH_INDEX, 0.3, pinch="index")  # it rests before letting go: the page stays there
    at_rest = sum(rig.scrolls())
    rig.hold(Pose.POINT, 0.3, dy=0.2)  # the hand comes back with the fingers open: nothing scrolls
    rig.swipes.queue.append(Recognition("swipe_down", 0.99))
    rig.hold(Pose.POINT, 0.1)
    assert sum(rig.scrolls()) == at_rest
    assert rig.pointer.events == [e for e in rig.pointer.events if e[0] != "press"], "it never clicks"
    rig.hold(Pose.POINT, 1.0)
    rig.swipes.queue.append(Recognition("swipe_up", 0.99))
    rig.hold(Pose.POINT, 0.1)
    assert rig.keys.taps == [SystemKey.NEXT_PAGE], "swipes count again after a moment"


def test_in_swipe_mode_a_pinch_flicked_sideways_changes_track():
    for dx, key in ((0.15, SystemKey.NEXT_TRACK), (-0.15, SystemKey.PREVIOUS_TRACK)):
        rig = Rig()
        rig.to_swipe()
        rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index")
        rig.hold(Pose.PINCH_INDEX, 0.3, dx=dx, dy=0.02, pinch="index")
        assert rig.keys.taps == []
        rig.hold(Pose.POINT, 0.2)
        assert rig.keys.taps == [key]
        assert rig.scrolls() == []


def test_a_pinch_named_while_the_hand_flies_does_nothing():
    """The thumb passes the index in a fast movement: no page is held, no track changes, nothing plays or pauses."""
    rig = Rig()
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, 0.2, dx=0.2, pinch="index")
    rig.hold(Pose.POINT, 0.6)
    assert rig.keys.taps == []
    assert rig.scrolls() == []


def test_a_thumb_that_brushes_the_finger_on_the_way_back_is_not_a_flick():
    rig = Rig()
    rig.to_swipe()
    rig.swipes.queue.append(Recognition("swipe_right", 0.99))
    rig.hold(Pose.POINT, 0.3, dx=0.2)
    rig.hold(Pose.POINT, 0.3)
    rig.hold(Pose.POINT, 0.1, dx=-0.06)
    rig.hold(Pose.PINCH_INDEX, 0.2, dx=-0.12, pinch="index")
    rig.hold(Pose.POINT, 1.0)
    assert rig.keys.taps == [SystemKey.NEXT_TRACK]


def test_flicks_in_a_row_all_count():
    rig = Rig()
    rig.to_swipe()
    for _ in range(4):
        rig.hold(Pose.PINCH_INDEX, 0.1, pinch="index")
        rig.hold(Pose.PINCH_INDEX, 0.25, dx=0.15, pinch="index")
        rig.hold(Pose.POINT, 0.3, dx=-0.15)
    assert rig.keys.taps == [SystemKey.NEXT_TRACK] * 4


@pytest.mark.parametrize(("before", "counts"), [(0.03, True), (0.1, True), (0.3, False)])
def test_a_swipe_up_wins_over_a_pinch_that_began_during_it(before, counts):
    rig = Rig(swipes_for="slides", scroll_gain=4000.0)
    rig.to_swipe()
    rig.hold(Pose.PINCH_INDEX, before, pinch="index", dy=-0.05 * before / 0.3)
    dragged = len(rig.scrolls())
    rig.swipes.queue.append(Recognition("swipe_up", 0.99))
    rig.hold(Pose.PINCH_INDEX, 0.2, pinch="index", dy=-0.1)
    rig.hold(Pose.POINT, 1.0)
    assert rig.keys.taps == ([SystemKey.NEXT_PAGE] if counts else [])
    assert (len(rig.scrolls()) == dragged) is counts, "the pinch doesn't pull the page as well"


@pytest.mark.parametrize("let_go", [False, True])
@pytest.mark.parametrize(("run_up_after", "counts"), [(-0.1, True), (0.3, False)])
def test_a_flick_up_whose_run_up_began_before_the_pinch_counts(run_up_after, counts, let_go):
    """The finger bends for the run-up and meets the thumb, longer than a brush; ``run_up_after`` the pinch began."""
    rig = Rig(swipes_for="slides", scroll_gain=4000.0)
    rig.to_swipe()
    seen_ms = rig.t_ms + round(run_up_after * 1000)
    rig.hold(Pose.PINCH_INDEX, 0.4, pinch="index", dy=0.06)
    assert rig.scrolls(), "the pinch pulls the page"
    if let_go:
        rig.hold(Pose.POINT, 0.05)
    rig.swipes.queue.append(Recognition("swipe_up", 0.99, seen_ms))
    rig.hold(Pose.POINT, 1.0)
    assert rig.keys.taps == ([SystemKey.NEXT_PAGE] if counts else [])


def test_a_thumb_that_brushes_the_finger_does_not_cost_the_swipe():
    def tracks(*, before=0.1, after=0.0, dx=0.15):
        rig = Rig()
        rig.to_swipe()
        rig.hold(Pose.PINCH_INDEX, before, pinch="index", dx=dx * before / 0.3)
        rig.hold(Pose.POINT, after) if after else None
        rig.swipes.queue.append(Recognition("swipe_right", 0.99))
        rig.hold(Pose.POINT if after else Pose.PINCH_INDEX, 0.2, pinch=None if after else "index", dx=dx)
        rig.hold(Pose.POINT, 1.5)
        return rig.keys.taps

    assert tracks() == [SystemKey.NEXT_TRACK], "the fingers met as the hand flew: once, and no play or pause"
    assert tracks(after=0.1) == [SystemKey.NEXT_TRACK], "they met just before"
    assert tracks(before=0.6, dx=0.0) == [], "a pinch that holds the page keeps it"


def test_losing_the_hand_for_a_moment_keeps_a_drag_but_not_for_long():
    rig = Rig(sleep_after_s=5.0)
    rig.to_mouse()
    rig.hold(Pose.PINCH_INDEX, 0.2, pinch="index")
    assert rig.gone(0.3).button is not None
    assert rig.gone(0.4).button is None
    assert rig.hold(Pose.POINT, 0.5).button is None, "nor does the hand press again when it comes back"


def test_settings_reject_bad_gesture_values():
    with pytest.raises(ValueError, match="volume_repeat_s"):
        ControlSettings(volume_repeat_s=0)
    with pytest.raises(ValueError, match="swipe_notches"):
        ControlSettings(swipe_notches=0)
