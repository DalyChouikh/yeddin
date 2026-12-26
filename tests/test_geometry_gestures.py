import pytest

from handmaker import FIST, OPEN, POINT, front_pinch, make_hand
from yeddin.domain.geometry import hand_features
from yeddin.domain.gestures import Pose, RulePoseClassifier, is_front_pinch


def test_open_hand_features():
    f = hand_features(make_hand(extended=OPEN))
    assert f.extended == (True, True, True, True, True)
    assert f.pinch_index > 0.6


def test_fist_features():
    f = hand_features(make_hand(extended=FIST))
    assert f.extended[1:] == (False, False, False, False)


@pytest.mark.parametrize("finger", ["index", "middle"])
def test_pinch_is_small(finger):
    f = hand_features(make_hand(extended=OPEN, pinch=finger))
    value = f.pinch_index if finger == "index" else f.pinch_middle
    assert value < 0.1


def test_features_are_scale_invariant():
    small, big = hand_features(make_hand(scale=0.7)), hand_features(make_hand(scale=1.6))
    assert small.extended == big.extended
    assert small.pinch_index == pytest.approx(big.pinch_index, rel=1e-4)


@pytest.mark.parametrize(
    ("extended", "pinch", "expected"),
    [(OPEN, None, Pose.OPEN_PALM), (FIST, None, Pose.FIST), (POINT, None, Pose.POINT), (OPEN, "index", Pose.NONE)],
)
def test_rule_classifier(extended, pinch, expected):
    hand = make_hand(extended=extended, pinch=pinch)
    assert RulePoseClassifier().classify(hand, hand_features(hand)) is expected


def test_fist_is_told_apart_from_a_pinch_with_curled_fingers():
    """Measured on real hands: a left pinch often curls middle, ring and pinky, but the index still reaches out."""
    pinch = make_hand(extended=frozenset({"thumb", "index"}), pinch="index")
    fist = make_hand(extended=FIST, pinch="index")  # thumb folded onto the index
    classifier = RulePoseClassifier()
    assert classifier.classify(pinch, hand_features(pinch)) is not Pose.FIST
    assert classifier.classify(fist, hand_features(fist)) is Pose.FIST


def test_a_pinch_from_the_front_touches_beside_the_index_tip():
    """The folded index reaches past the thumb: their tips are apart although they touch."""
    f = hand_features(front_pinch())
    assert f.folded
    assert f.pinch_index > 0.25, "the tips"
    assert f.touch_index < 0.05, "the thumb and the last part of the index"
    assert is_front_pinch(f)


def test_a_front_pinch_needs_the_thumb_on_the_index():
    f = hand_features(front_pinch(gap=0.035))
    assert f.folded
    assert f.touch_index > 0.3
    assert not is_front_pinch(f)


def test_neither_a_fist_nor_a_straight_index_is_a_front_pinch():
    assert not is_front_pinch(hand_features(make_hand(extended=FIST)))
    assert not is_front_pinch(hand_features(front_pinch(drop=0.05))), "the index hangs far below its knuckle"
    straight = hand_features(make_hand(extended=POINT, pinch="index"))
    assert not straight.folded
    assert not is_front_pinch(straight)


def test_reach_is_short_for_curled_fingers():
    open_reach = hand_features(make_hand(extended=OPEN)).reach
    fist_reach = hand_features(make_hand(extended=FIST)).reach
    assert min(open_reach) > 1.5
    assert max(fist_reach) < 1.1
