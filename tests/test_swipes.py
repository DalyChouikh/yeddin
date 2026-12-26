"""The swipe rule that looks at the movement (yeddin.application.swipes), with a motion model that is told what to
say. One palm length is 0.09 image heights here (make_hand)."""

import numpy as np
import pytest

from handmaker import POINT, make_hand
from yeddin.application.gesture_recognition import NONE, Recognition
from yeddin.application.swipes import StrokeSwipeDetector, pace
from yeddin.domain.features import MOTION_STEPS, POSE_SIZE

FRAME_MS = 33
PALM = 0.09


class ToldModel:
    """Names the direction the hand moved in over the last frames, with the given confidence; else none."""

    classes = (NONE, "swipe_left", "swipe_right", "swipe_up", "swipe_down")
    input_shape = (MOTION_STEPS, POSE_SIZE)

    def __init__(self, confidence, frames=8):
        self.confidence = confidence
        self.frames = frames  # how far it looks back: the more, the later it is sure, and the longer it stays so

    def predict(self, x):
        dx, dy = (x[0, -1, :2] - x[0, -self.frames, :2]).tolist()
        probs = np.full(5, 0.0, np.float32)
        moving = max(abs(dx), abs(dy)) > 0.15
        k = (2 if dx > 0 else 1) if abs(dx) > abs(dy) else (4 if dy > 0 else 3)
        probs[k if moving else 0] = self.confidence if moving else 1.0
        probs[0] = 1.0 - probs[1:].sum()
        return probs[None]


class Hand:
    """Moves a pointing hand about and keeps what was found."""

    def __init__(self, confidence=0.97, detector=None):
        self.detector = detector or StrokeSwipeDetector(ToldModel(confidence), mirrored=True)
        self.at = np.array([0.5, 0.5])
        self.t = 0
        self.found: list[Recognition] = []
        self.rest(2.0)

    def frame(self):
        self.t += FRAME_MS
        if (r := self.detector.update(self.t, make_hand(extended=POINT, image_xy=tuple(self.at.tolist())))) is not None:
            self.found.append(r)

    def gone(self, seconds):
        for _ in range(round(seconds * 1000 / FRAME_MS)):
            self.t += FRAME_MS
            assert self.detector.update(self.t, None) is None

    def rest(self, seconds):
        for _ in range(round(seconds * 1000 / FRAME_MS)):
            self.frame()

    def move(self, dx, dy, seconds):
        """``dx``, ``dy`` in palm lengths, starting and stopping gently as a hand does."""
        start, n = self.at.copy(), max(2, round(seconds * 1000 / FRAME_MS))
        for k in range(1, n + 1):
            u = k / n
            self.at = start + np.array([dx, dy]) * PALM * (u**3 * (10 - 15 * u + 6 * u * u))
            self.frame()

    @property
    def labels(self):
        return [r.label.removeprefix("swipe_") for r in self.found]


DIRECTIONS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


@pytest.mark.parametrize("name", DIRECTIONS)
def test_a_swipe_the_model_is_not_sure_of_counts_once(name):
    dx, dy = DIRECTIONS[name]
    hand = Hand(confidence=0.6)
    hand.move(1.2 * dx, 1.2 * dy, 0.35)
    hand.rest(0.2)
    hand.move(-1.2 * dx, -1.2 * dy, 0.5)  # the hand comes back
    hand.rest(1.0)
    assert hand.labels == [name]


@pytest.mark.parametrize("name", DIRECTIONS)
def test_a_swipe_counts_with_the_wrist_under_the_edge_of_the_picture(name):
    """As with the elbow on the desk, in front of a laptop's camera."""
    dx, dy = DIRECTIONS[name]
    hand = Hand()
    hand.move(0, 4.8, 3.0)
    hand.rest(2.0)
    hand.found.clear()
    points = make_hand(extended=POINT, image_xy=tuple(hand.at.tolist())).landmarks
    assert points[0, 1] > 1.0 > points[5:, 1].max(), "the wrist is out of the picture, the fingers aren't"
    hand.move(0.8 * dx, 0.5 * dy, 0.3)
    hand.rest(0.8)
    assert hand.labels == [name]


def test_the_movement_alone_is_never_enough():
    hand = Hand(confidence=0.45)
    hand.move(0, -1.5, 0.3)
    hand.rest(0.5)
    assert hand.labels == []


def test_the_surer_the_model_the_smaller_the_swipe_can_be():
    found = {}
    for confidence in (0.55, 0.8, 0.97):
        for travel, seconds in ((0.25, 0.4), (0.4, 0.3), (1.0, 0.35)):
            hand = Hand(confidence)
            hand.move(travel, 0, seconds)
            hand.rest(0.5)
            found[confidence, travel] = hand.labels
    assert [k for k, v in found.items() if v == ["right"]] == [
        (0.55, 1.0), (0.8, 0.4), (0.8, 1.0), (0.97, 0.25), (0.97, 0.4), (0.97, 1.0),
    ]  # fmt: skip


def test_up_then_down_both_count_without_waiting():
    hand = Hand(confidence=0.97)
    hand.move(0, -1.0, 0.3)
    hand.rest(0.15)
    hand.move(0, 1.0, 0.45)  # back home: not a swipe
    hand.rest(0.3)
    hand.move(0, 1.0, 0.3)
    hand.rest(0.15)
    hand.move(0, -1.0, 0.45)
    hand.rest(0.5)
    assert hand.labels == ["up", "down"]


def test_the_way_back_of_a_stroke_that_did_not_count_does_not_count_either():
    hand = Hand(confidence=0.6)
    hand.move(0, -1.2, 1.4)  # raised slowly
    hand.rest(0.3)
    hand.move(0, 1.2, 0.35)  # dropped quickly
    hand.rest(1.0)
    assert hand.labels == []


@pytest.mark.parametrize("seconds", [0.7, 1.0, 1.6])
@pytest.mark.parametrize("frames", [8, 24])
def test_the_end_of_a_way_back_is_still_the_way_back(seconds, frames):
    hand = Hand(detector=StrokeSwipeDetector(ToldModel(0.99, frames), mirrored=True))
    hand.move(-1.8, 0, 0.3)
    hand.rest(0.4)
    hand.move(1.8, 0, seconds)
    hand.rest(1.2)
    assert hand.labels == ["left"]


@pytest.mark.parametrize("creep", [0.0, 0.08])
def test_a_swipe_the_other_way_counts_soon_after_the_way_back(creep):
    hand = Hand(confidence=0.97)
    hand.move(-1.2, 0, 0.3)
    hand.rest(0.2)
    hand.move(1.2 - creep, 0, 0.5)
    hand.move(creep, 0, 0.4)  # it comes to rest slowly
    hand.move(1.2, 0, 0.3)
    hand.rest(0.5)
    assert hand.labels == ["left", "right"]


@pytest.mark.parametrize("lost", [0.3, 0.6, 0.8])
def test_home_is_remembered_when_the_hand_is_lost_in_a_fast_swipe(lost):
    hand = Hand(confidence=0.97)
    hand.at = hand.at - np.array([1.2 * PALM, 0])  # too fast for the camera: it is seen again at the far end
    hand.gone(lost)
    hand.rest(0.8)
    hand.move(1.2, 0, 0.35)
    hand.rest(1.0)
    assert "right" not in hand.labels


def test_a_swipe_that_goes_well_past_home_counts():
    hand = Hand(confidence=0.97)
    hand.move(0, -0.8, 0.3)
    hand.rest(0.3)
    hand.move(0, 2.0, 0.4)
    hand.rest(0.8)
    assert hand.labels == ["up", "down"]


@pytest.mark.parametrize(("confidence", "labels"), [(0.6, ["up"]), (0.8, ["up", "down"])])
def test_a_way_back_that_goes_too_far_needs_a_model_that_is_sure(confidence, labels):
    hand = Hand(confidence=confidence)
    hand.move(0, -1.0, 0.25)
    hand.move(0, 1.9, 0.35)
    hand.rest(0.8)
    assert hand.labels == labels


def test_swipes_in_a_row():
    hand = Hand(confidence=0.97)
    for _ in range(5):
        hand.move(-1.0, 0, 0.25)
        hand.move(1.0, 0, 0.35)
    hand.rest(0.5)
    assert hand.labels == ["left"] * 5


def test_a_dip_before_going_up_is_not_a_swipe_down():
    hand = Hand(confidence=0.97)
    hand.move(0, 0.24, 0.25)
    hand.move(0, -1.2, 0.35)
    hand.rest(0.5)
    assert hand.labels == ["up"]


def test_a_slow_movement_is_not_a_swipe():
    hand = Hand(confidence=0.3)
    for k in range(6):
        hand.move(1.2 * (-1) ** k, 0.3, 1.2)
    assert hand.labels == []


def test_the_gate_must_have_been_held():
    class Gate:
        open = False

        def update(self, t_ms, hand): ...
        def reset(self): ...
        def swiped(self, t_ms): ...
        def held(self, t_ms):
            return self.open

    gate = Gate()
    hand = Hand(detector=StrokeSwipeDetector(ToldModel(0.97), mirrored=True, gate=gate))
    hand.move(1.0, 0, 0.3)
    hand.rest(2.0)
    assert hand.labels == []
    gate.open = True
    hand.move(-1.0, 0, 0.3)
    hand.rest(0.5)
    assert hand.labels == ["left"]


def flick_up_with_a_run_up(hand, *, stays=0.1):
    """The finger rests pointing up: down it goes, not very fast, and up in a flick, to where it was."""
    hand.move(0, 1.2, 0.45)
    hand.rest(stays)
    hand.move(0, -1.2, 0.2)


@pytest.mark.parametrize("stays", [0.0, 0.2, 0.4])
def test_the_run_up_of_a_flick_up_is_not_a_swipe_down(stays):
    hand = Hand(confidence=0.7)
    for _ in range(4):
        flick_up_with_a_run_up(hand, stays=stays)
        hand.rest(0.3)  # too short a rest to be sure where the hand is at home
    assert hand.labels == ["up"] * 4


def test_a_flick_up_with_a_twitch_on_its_way_counts_once():
    hand = Hand(confidence=0.7)
    hand.rest(0.5)
    hand.move(0, 1.2, 0.45)
    hand.move(0, -0.7, 0.12)
    hand.move(0, 0.3, 0.07)
    hand.move(0, -0.8, 0.15)
    hand.rest(0.5)
    assert hand.labels == ["up"]


def test_a_run_up_that_the_model_did_not_see_is_not_needed():
    class OnlyUp(ToldModel):
        def predict(self, x):
            probs = super().predict(x)
            probs[0, 0] += probs[0, 4]
            probs[0, 4] = 0
            return probs

    hand = Hand(detector=StrokeSwipeDetector(OnlyUp(0.7), mirrored=True))
    flick_up_with_a_run_up(hand)
    hand.rest(2.5)
    hand.move(0, 1.2, 0.3)
    hand.move(0, -1.2, 0.6)  # but this one comes back slowly
    hand.rest(0.5)
    assert hand.labels == ["up"]


def test_a_swipe_down_counts_as_soon_as_the_hand_comes_back_slowly():
    hand = Hand(confidence=0.7)
    hand.move(0, 1.2, 0.3)
    assert hand.labels == [], "it could still be a run-up"
    hand.move(0, -1.2, 0.6)
    assert hand.labels == ["down"]


def test_a_swipe_down_counts_when_the_hand_stays_down():
    hand = Hand(confidence=0.7)
    hand.move(0, 1.2, 0.3)
    hand.rest(0.7)
    assert hand.labels == ["down"]
    hand.rest(1.0)
    assert hand.labels == ["down"]


def test_a_swipe_down_counts_when_the_hand_is_gone_after_it():
    hand = Hand(confidence=0.7)
    hand.move(0, 1.2, 0.3)
    t = hand.t
    found = [r for k in range(1, 20) if (r := hand.detector.update(t + k * FRAME_MS, None)) is not None]
    assert [r.label for r in found] == ["swipe_down"]


def test_a_dip_before_a_flick_to_the_side_is_not_a_swipe_down():
    hand = Hand(confidence=0.7)
    hand.move(0, 0.8, 0.25)
    hand.move(1.6, 0, 0.3)
    hand.rest(1.0)
    assert hand.labels == ["right"]


def test_the_pace_is_the_fastest_tenth_of_a_second_one_way():
    t = np.arange(0, 400, 33)
    y = 1.2 / (1 + np.exp(-(t - 200) / 25))
    fastest = 1.2 * 10 * (2 / (1 + np.exp(-50 / 25)) - 1)
    assert pace(t, y) == pytest.approx(fastest, rel=0.05)
    assert pace(t, -y) == 0, "only the way asked for"


def test_a_slow_camera_tells_a_run_up_from_a_swipe_down_too(monkeypatch):
    monkeypatch.setitem(globals(), "FRAME_MS", 66)
    hand = Hand(confidence=0.7)
    flick_up_with_a_run_up(hand)
    hand.rest(1.0)
    hand.move(0, 1.2, 0.3)
    hand.move(0, -1.2, 0.6)
    assert hand.labels == ["up", "down"]
