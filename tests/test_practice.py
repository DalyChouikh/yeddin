"""The practice: the real controller, with scripted poses, and what it does to the things on the screen."""

from itertools import pairwise

from test_gesture_control import Rig
from test_zoom import Hands
from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.gesture_recognition import Recognition
from yeddin.application.practice import (
    CHEER_S,
    ONE_HAND_S,
    ONE_SEEN_S,
    SLEEP_S,
    STEPS,
    STUCK_S,
    UNSEEN_S,
    ZOOM_MOST,
    Practice,
    PracticeOutput,
    practice_settings,
)
from yeddin.core.settings import ControlSettings, Settings
from yeddin.domain.gestures import Pose
from yeddin.domain.hand import Handedness
from yeddin.domain.ports import MouseButton, SystemKey

RIGHT, LEFT = Handedness.RIGHT, Handedness.LEFT


class Trainee(Rig):
    """A ``Rig`` whose outputs go to the practice."""

    def __init__(self, **settings):
        output = PracticeOutput()
        super().__init__(pointer=output, keys=output, **settings)
        self.practice = Practice(self.ctrl.go_to, output)

    def after(self, status):
        self.practice.feed(self.t_ms / 1000, status, (RIGHT,), RIGHT)


class Alone:
    """The practice without a controller: only what it is told."""

    def __init__(self, step):
        self.asked = []
        self.p = Practice(self.asked.append, PracticeOutput())
        while self.p.step.name != step:
            self.p.skip()
        self.t = 0.0

    def feed(self, seconds=0.03, state=None, hands=(RIGHT,)):
        self.t += seconds
        self.p.feed(self.t, ControlStatus(state or self.p.step.start), hands, RIGHT)
        return self.p


def test_every_step_begins_where_the_one_before_ends():
    for before, after in pairwise(STEPS):
        assert after.start is (before.leads_to or before.start), after.name


def test_a_target_is_reached_by_moving_there_and_the_second_one_ends_the_step():
    a = Alone("move")
    a.feed()
    a.p.output.move_to(0.5, 0.5)
    a.p.output.move_to(0.24, 0.30)
    assert (a.feed().target, a.p.cheering) == (1, False)
    a.p.output.move_to(0.76, 0.70)
    assert a.feed().cheering
    a.feed(CHEER_S + 0.1)
    assert a.p.step.name == "click"


def test_only_a_left_click_on_the_button_counts():
    a = Alone("click")
    a.feed()
    left, right = MouseButton.LEFT, MouseButton.RIGHT
    for x, button, works in ((0.1, left, False), (0.5, right, False), (0.5, left, True)):
        a.p.output.move_to(x, 0.5)
        a.p.output.press(button)
        a.p.output.release(button)
        assert a.feed().cheering is works


def test_the_music_does_what_the_keys_say():
    a = Alone("track")
    a.feed()
    a.p.output.tap(SystemKey.PREVIOUS_TRACK)
    assert not a.feed().cheering
    a.p.output.tap(SystemKey.NEXT_TRACK)
    assert a.feed().cheering
    a.feed(CHEER_S + 0.1)
    a.feed()
    a.p.output.tap(SystemKey.NEXT_TRACK)
    assert not a.feed().cheering
    a.p.output.tap(SystemKey.PREVIOUS_TRACK)
    assert (a.feed().track, a.p.cheering) == (0, True)
    a.feed(CHEER_S + 0.1)
    a.feed()
    a.p.output.tap(SystemKey.PLAY_PAUSE)
    assert (a.feed().playing, a.p.cheering) == (False, True)
    a.feed(CHEER_S + 0.1)
    a.feed()
    for key, way in ((SystemKey.VOLUME_UP, 1), (SystemKey.VOLUME_DOWN, -1)):
        before = a.p.volume
        for _ in range(3):
            assert not a.p.cheering
            a.p.output.tap(key)
            a.feed()
        assert (a.p.cheering, (a.p.volume - before) * way > 0.25) == (True, True)
        a.feed(CHEER_S + 0.1)
        a.feed()
    a.p.output.tap(SystemKey.MUTE)
    assert (a.feed().muted, a.p.cheering) == (True, True)


def test_a_zoom_with_both_hands_changes_the_picture():
    a = Alone("zoom")
    a.feed(hands=(RIGHT, LEFT))
    a.p.output.zoom(130)
    assert (a.feed(hands=(RIGHT, LEFT)).zoomed, a.p.cheering) == (130, False)
    a.p.output.zoom(130)
    assert a.feed(hands=(RIGHT, LEFT)).cheering
    a.p.output.zoom(5000)
    a.feed(CHEER_S + 0.1, hands=(RIGHT, LEFT))
    assert (a.p.step.name, a.p.zoomed) == ("zoom_out", ZOOM_MOST), "more than the picture shows would have to come back"
    a.feed(hands=(RIGHT, LEFT))
    a.p.output.zoom(-250)
    assert a.feed(hands=(RIGHT, LEFT)).cheering
    a.feed(CHEER_S + 0.1)
    assert a.p.step.name == "switch"


def test_who_first_zooms_the_wrong_way_need_not_make_up_for_it():
    a = Alone("zoom")
    for units, works in ((-500, False), (200, False), (50, True)):
        a.feed(hands=(RIGHT, LEFT))
        a.p.output.zoom(units)
        assert a.feed(hands=(RIGHT, LEFT)).cheering is works


def test_the_zoom_step_says_which_hand_is_missing_and_never_holds_up_who_has_one_free():
    a = Alone("zoom")
    a.feed()
    assert a.feed(1.0).tip == ""
    assert "one hand" in a.feed(ONE_SEEN_S).tip
    assert a.feed(hands=(RIGHT, LEFT)).tip == ""
    a.feed(STUCK_S, hands=(RIGHT, LEFT))
    assert a.p.tip == a.p.step.tip, "both are there, so it is something else"
    for _ in range(round(ONE_HAND_S)):
        a.feed(1.0)
        assert a.p.step.name == "zoom"
    a.feed(1.0)
    assert a.p.step.name == "switch", "nor by the step after it, which needs both hands too"

    c = Alone("zoom")
    c.feed(hands=(LEFT,))
    assert c.feed(ONE_SEEN_S + 0.1, hands=(LEFT,)).other_hand is None, "no hand is the wrong one here"
    assert "one hand" in c.p.tip

    b = Alone("zoom")
    b.feed()
    for _ in range(60):
        b.feed(1.0, hands=())
    assert b.p.step.name == "zoom", "nobody is there: it waits"


def test_a_mode_left_by_accident_is_put_back():
    a = Alone("track")
    a.feed(state=ControlState.MOUSE)
    assert a.asked == [ControlState.SWIPE]
    a.feed()
    a.feed(state=ControlState.SLEEPING)
    a.feed(state=ControlState.SLEEPING)
    assert a.asked == [ControlState.SWIPE] * 2


def test_on_the_way_to_sleep_the_other_mode_is_no_accident():
    a = Alone("sleep")
    a.feed()
    a.feed(state=ControlState.MOUSE)
    a.feed(state=ControlState.MOUSE)
    assert a.asked == []
    assert a.feed(state=ControlState.SLEEPING).cheering


AS_IN_USE = {"switch_hold_s": ControlSettings().switch_hold_s, "sleep_hold_s": ControlSettings().sleep_hold_s}


def test_the_three_seconds_to_sleep_are_three():
    assert round(SLEEP_S) == 3, "the step and its tips say so"


def test_the_way_to_sleep_is_one_even_though_the_mode_changes_on_it():
    r = Trainee(**AS_IN_USE)
    p = r.practice
    while p.step.name != "sleep":
        p.skip()
    r.hold(Pose.POINT, 0.3)
    seen = []
    for _ in range(120):
        r.hold(Pose.OPEN_PALM, 1 / 30)
        if p.cheering:
            break
        seen.append((p.held, p.tip))
    held, tips = [h for h, _ in seen], [t for _, t in seen]
    assert held == sorted(held)
    assert max(b - a for a, b in pairwise(held)) < 0.05, "it neither jumps nor starts again"
    assert held[-1] > 0.95
    assert tips[0] == ""
    assert "Keep holding" in tips[-1]
    assert (p.cheering, p.held, p.tip) == (True, 0, "")


def test_the_ring_fills_for_every_pose_that_has_to_be_held():
    for name, pose in (
        ("wake", Pose.OPEN_PALM),
        ("switch", Pose.OPEN_PALM),
        ("mute", Pose.FIST),
        ("begin", Pose.OPEN_PALM),
    ):
        r = Trainee(wake_hold_s=0.8, switch_hold_s=0.8, mute_hold_s=0.8)
        p = r.practice
        while p.step.name != name:
            p.skip()
        r.hold(Pose.POINT, 0.3)
        assert p.held == 0, name
        r.hold(pose, 0.5)
        assert 0.3 < p.held < 0.9, name
        r.hold(pose, 0.6)
        assert (p.cheering, p.held) == (True, 0), name


def test_who_lowers_the_hand_when_the_mode_changes_is_told_that_it_was_too_early():
    r = Trainee(**AS_IN_USE)
    p = r.practice
    while p.step.name != "sleep":
        p.skip()
    r.hold(Pose.POINT, 0.3)
    r.hold(Pose.OPEN_PALM, 1.8)
    assert 0.4 < p.held < 0.7
    r.hold(Pose.POINT, 0.5)
    assert (p.step.name, p.cheering, p.held) == ("sleep", False, 0)
    assert "Too short" in p.tip
    r.hold(Pose.OPEN_PALM, 3.3)
    assert p.cheering


def test_the_ring_begins_again_where_a_moving_hand_makes_the_real_hold_begin_again():
    r = Trainee(**AS_IN_USE)
    p = r.practice
    while p.step.name != "sleep":
        p.skip()
    r.hold(Pose.POINT, 0.3)
    r.hold(Pose.OPEN_PALM, 2.4)
    assert p.held > 0.6
    r.hold(Pose.OPEN_PALM, 0.6, dy=0.2)
    assert (p.held, p.cheering) == (0, False)
    assert "Too short" in p.tip
    full = 0.0
    for _ in range(120):
        r.hold(Pose.OPEN_PALM, 1 / 30)
        if p.cheering:
            break
        full = p.held
    assert p.cheering
    assert full > 0.9, "it closes when Yeddin falls asleep, not before or after"


def test_a_tip_shows_only_to_those_who_need_it():
    a = Alone("scroll")
    a.feed()
    assert a.feed(1.0).tip == ""
    assert a.feed(STUCK_S).tip == a.p.step.tip
    a.p.output.scroll(-800)
    assert a.feed().tip == ""

    b = Alone("wake")
    b.feed(hands=())
    assert "camera" in b.feed(UNSEEN_S + 0.1, hands=()).tip
    assert b.feed().tip == ""
    b.p.needs_light = True
    assert b.feed().tip == "", "the hand is seen all the same"
    assert "light" in b.feed(UNSEEN_S + 0.1, hands=()).tip


def test_the_hand_it_does_not_follow_is_noticed():
    a = Alone("wake")
    a.feed(hands=(LEFT,))
    assert a.p.other_hand is None, "it may be a mistake of one picture"
    assert a.feed(1.5, hands=(LEFT,)).other_hand is LEFT
    assert "left" in a.p.tip
    assert a.feed().other_hand is None


def test_skipping_goes_through_all_of_it():
    a = Alone("wake")
    for _ in STEPS:
        assert not a.p.finished
        a.p.skip()
    assert a.p.finished
    assert not a.p.by_hand


def test_a_whole_practice_with_the_real_controller():
    r = Trainee()
    p = r.practice

    def cheer(name):
        assert (p.step.name, p.cheering) == (name, True)
        r.hold(Pose.RELAXED, CHEER_S + 0.2)

    def skip(*names):
        for name in names:
            assert p.step.name == name
            p.skip()
            r.hold(Pose.RELAXED, 0.1)

    r.hold(Pose.OPEN_PALM, 0.7)
    cheer("wake")
    skip("move", "click")  # that takes a real hand
    r.hold(Pose.TWO_FINGERS, 0.5)
    r.hold(Pose.TWO_FINGERS, 0.5, dy=-0.3)
    cheer("scroll")
    skip("zoom", "zoom_out")  # two of them: see below
    r.hold(Pose.OPEN_PALM, 0.7)
    cheer("switch")
    r.hold(Pose.POINT, 0.1)
    r.swipes.queue.append(Recognition("swipe_right", 0.99))
    r.hold(Pose.POINT, 0.1)
    cheer("track")
    assert p.track == 1
    r.hold(Pose.POINT, 0.5)
    r.swipes.queue.append(Recognition("swipe_left", 0.99))
    r.hold(Pose.POINT, 0.1)
    cheer("track_back")
    assert p.track == 0
    r.hold(Pose.PINCH_INDEX, 0.2, pinch="index")
    r.hold(Pose.POINT, 0.4)
    cheer("pause")
    assert not p.playing
    r.hold(Pose.THUMBS_UP, 2.0)
    cheer("volume")
    r.hold(Pose.THUMBS_DOWN, 2.0)
    cheer("volume_down")
    r.hold(Pose.FIST, 0.8)
    cheer("mute")
    assert p.muted
    r.hold(Pose.OPEN_PALM, 1.7)
    assert (p.step.name, p.cheering) == ("sleep", True)
    r.hold(Pose.OPEN_PALM, 3.0)
    assert (p.step.name, p.cheering) == ("begin", False), "the hand that put it to sleep doesn't wake it"
    assert "again" in p.tip
    r.hold(Pose.RELAXED, 0.3)
    assert p.tip == ""
    r.hold(Pose.OPEN_PALM, 0.7)
    cheer("begin")
    assert p.finished
    assert p.by_hand


def test_two_real_pinches_zoom_the_picture_and_press_nothing():
    output = PracticeOutput()
    hands = Hands(pointer=output)
    practice = Practice(hands.control.go_to, output)
    while practice.step.name != "zoom":
        practice.skip()
    pressed = False

    def show(apart, pinched, frames):
        nonlocal pressed
        for k in range(frames):
            status = hands.show(
                0.0, mouse=pinched, other=pinched, apart=hands.apart + (apart - hands.apart) / (frames - k)
            )
            practice.feed(hands.t_ms / 1000, status, (RIGHT, LEFT), RIGHT)
            pressed = pressed or practice.pressed

    show(0.4, False, 10)
    show(0.4, True, 10)
    show(0.7, True, 30)
    assert (practice.step.name, practice.cheering) == ("zoom", True)
    large = practice.zoomed
    show(0.7, False, 60)
    assert (practice.step.name, practice.cheering) == ("zoom_out", False)
    show(0.7, True, 10)
    show(0.4, True, 30)
    assert (practice.step.name, practice.cheering, pressed) == ("zoom_out", True, False)
    assert practice.zoomed < large


def test_the_practice_keeps_the_users_own_settings():
    control = ControlSettings(swipes_for="slides", dominant_hand=LEFT, scroll_gain=1000.0)
    control = practice_settings(Settings(control=control)).control
    assert (control.swipes_for, control.dominant_hand, control.scroll_gain) == ("videos", LEFT, 1000.0)
