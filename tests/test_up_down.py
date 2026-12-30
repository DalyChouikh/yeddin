"""Which of two ways, up and down, was the flick (yeddin.application.up_down), through the whole swipe rule."""

import numpy as np
import pytest

from test_swipes import FRAME_MS, PALM, Hand, ToldModel
from yeddin.application.swipes import StrokeSwipeDetector
from yeddin.application.up_down import pace

UP, DOWN = -1, 1
LABELS = {UP: "up", DOWN: "down"}


def with_run_up(hand, way, *, stays=0.1):
    """Scrolling on: back a little gently, then the flick, to where the hand was."""
    hand.move(0, -1.2 * way, 0.45)
    hand.rest(stays)
    hand.move(0, 1.2 * way, 0.2)


def comes_back(hand, way):
    """One swipe: the flick, then back at leisure."""
    hand.move(0, 1.2 * way, 0.2)
    hand.rest(0.1)
    hand.move(0, -1.2 * way, 0.5)


@pytest.mark.parametrize("way", [UP, DOWN])
@pytest.mark.parametrize("stays", [0.0, 0.2])
def test_the_run_up_does_not_count_and_the_flick_does(way, stays):
    hand = Hand(confidence=0.7)
    for _ in range(4):
        with_run_up(hand, way, stays=stays)
        hand.rest(0.4)
    assert hand.labels == [LABELS[way]] * 4


@pytest.mark.parametrize("way", [UP, DOWN])
def test_the_way_back_does_not_count_and_the_flick_does(way):
    hand = Hand(confidence=0.7)
    for _ in range(4):
        comes_back(hand, way)
        hand.rest(0.6)
    assert hand.labels == [LABELS[way]] * 4


@pytest.mark.parametrize("way", [UP, DOWN])
def test_a_swipe_counts_while_the_hand_still_flicks(way):
    hand = Hand(confidence=0.7)
    with_run_up(hand, way)
    hand.rest(0.4)
    hand.move(0, -1.2 * way, 0.45)
    hand.rest(0.1)
    before = len(hand.found)
    hand.move(0, 1.2 * way, 0.2)
    assert len(hand.found) == before + 1


def test_changing_from_next_to_previous_is_learned_in_a_few_flicks():
    hand = Hand(confidence=0.7)
    for way in (UP, DOWN):
        for _ in range(5):
            with_run_up(hand, way)
            hand.rest(0.4)
    assert hand.labels[:5] == ["up"] * 5
    assert hand.labels[-3:] == ["down"] * 3


@pytest.mark.parametrize("way", [UP, DOWN])
def test_the_first_swipe_after_a_while_counts_when_nothing_follows(way):
    hand = Hand(confidence=0.7)
    hand.move(0, 1.2 * way, 0.3)
    hand.rest(1.0)
    assert hand.labels == [LABELS[way]]


def test_a_flick_with_a_twitch_on_its_way_counts_once():
    hand = Hand(confidence=0.7)
    hand.move(0, 1.2, 0.45)
    hand.move(0, -0.7, 0.12)
    hand.move(0, 0.3, 0.07)
    hand.move(0, -0.8, 0.15)
    hand.rest(0.5)
    assert hand.labels == ["up"]


@pytest.mark.parametrize("way", [UP, DOWN])
def test_a_flick_the_tracker_loses_for_a_frame_does_not_count_again_at_the_next_run_up(way):
    hand = Hand(confidence=0.7)
    for _ in range(4):
        hand.move(0, -1.2 * way, 0.6)
        for step in (0.41, -0.21):  # it counts at the first; the second is the tracker's mistake
            hand.at[1] += step * way * PALM
            hand.frame()
        hand.move(0, way, 0.2)
        hand.rest(0.3)
    assert hand.labels == [LABELS[way]] * 4
    hand.move(0, -1.2 * way, 0.6)
    assert len(hand.labels) == 4


class ShortSighted(ToldModel):
    """Sees no swipe any more after a while, as with flicks of the finger alone."""

    blind = False

    def predict(self, x):
        probs = super().predict(x)
        return np.array([[1, 0, 0, 0, 0]], np.float32) if self.blind else probs


def test_the_same_flick_again_counts_without_the_model():
    model = ShortSighted(0.7)
    hand = Hand(detector=StrokeSwipeDetector(model, mirrored=True))
    for k in range(6):
        model.blind = k >= 3
        with_run_up(hand, DOWN)
        hand.rest(0.4)
    assert hand.labels == ["down"] * 6


def test_a_row_does_not_go_on_by_itself():
    """Only what the model saw keeps it going: one mistake went on for more than a minute."""
    model = ShortSighted(0.7)
    hand = Hand(detector=StrokeSwipeDetector(model, mirrored=True))
    for flick in range(40):
        model.blind = flick >= 4
        with_run_up(hand, DOWN)
        hand.rest(0.4)
    seen = hand.found[3].seen_ms
    assert 20 < len(hand.found) < 36
    assert hand.found[-1].seen_ms - seen < 31_000


def test_without_the_model_nothing_starts_a_row():
    model = ShortSighted(0.7)
    model.blind = True
    hand = Hand(detector=StrokeSwipeDetector(model, mirrored=True))
    for _ in range(6):
        with_run_up(hand, DOWN)
        hand.rest(0.4)
    assert hand.labels == []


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


@pytest.mark.parametrize("way", [UP, DOWN])
def test_a_slow_camera_tells_them_apart_too(way, monkeypatch):
    monkeypatch.setattr("test_swipes.FRAME_MS", 2 * FRAME_MS)
    hand = Hand(confidence=0.7)
    for _ in range(4):
        with_run_up(hand, way)
        hand.rest(0.4)
    assert hand.labels == [LABELS[way]] * 4
