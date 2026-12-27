"""Runs the real MediaPipe model (downloaded once into the user's model cache)."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from handmaker import OPEN, POINT, make_hand
from yeddin.core.paths import models_dir
from yeddin.core.settings import TrackingSettings
from yeddin.domain.geometry import hand_features
from yeddin.domain.hand import Handedness
from yeddin.infrastructure.model_store import HAND_LANDMARKER, ModelStoreError, ensure_model

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def tracker():
    from yeddin.infrastructure.mediapipe_tracker import MediaPipeHandTracker

    try:
        model = ensure_model(HAND_LANDMARKER, models_dir())
    except ModelStoreError as exc:
        pytest.skip(f"model unavailable: {exc}")
    t = MediaPipeHandTracker(model, TrackingSettings())
    yield t
    t.close()


@pytest.fixture(scope="module")
def pictures():
    """The left half shows the first hand, the right half the second: L and R, or neither (-)."""
    trailer = Image.open(Path(__file__).parents[1] / "docs/images/trailer.jpg").convert("RGB")
    left = np.asarray(trailer.crop((416, 0, 752, 324)).resize((320, 480)))
    halves = {"L": left, "R": left[:, ::-1], "-": np.full_like(left, 110)}
    return lambda which: np.hstack([halves[side] for side in which])


def test_no_hand_in_blank_image(tracker):
    frame = np.full((480, 640, 3), 127, np.uint8)
    assert tracker.detect(frame, 1, Handedness.RIGHT) == ()


def test_repeated_timestamps_are_tolerated(tracker):
    frame = np.zeros((240, 320, 3), np.uint8)
    tracker.detect(frame, 10, Handedness.RIGHT)
    tracker.detect(frame, 10, Handedness.RIGHT)  # would raise inside MediaPipe without the guard


@pytest.mark.parametrize(
    ("scenes", "seen"),
    [
        ((("R-", 20), ("RL", 10)), "LR"),  # the hand that moves the mouse comes second
        ((("L-", 20), ("LR", 10)), "L"),  # it was there first: the other one isn't worth the work
        ((("R-", 8), ("--", 3), ("L-", 3), ("LR", 20)), "L"),  # a short look at the other one changes nothing
        ((("R-", 20), ("--", 3), ("RL", 10)), "LR"),  # both lost for a moment
        ((("R-", 20), ("RL", 10), ("--", 70), ("L-", 3), ("LR", 10)), "L"),  # after two seconds, one is enough again
    ],
)
def test_the_hand_that_moves_the_mouse_is_found_beside_the_other_one(tracker, pictures, scenes, seen):
    begin = tracker._last_timestamp
    for seconds in (1, 4, 5):  # forget the test before
        tracker.detect(pictures("--"), begin + 1000 * seconds, Handedness.LEFT)
    found = []
    for number, which in enumerate(which for which, times in scenes for _ in range(times)):
        hands = tracker.detect(pictures(which), begin + 5033 + 33 * number, Handedness.LEFT)
        found.append("".join(sorted(hand.handedness.value[0] for hand in hands)))
    assert found[-8:] == [seen] * 8, found


def test_with_both_the_other_hand_is_found_too_and_the_first_one_stays_exactly_where_it_is(tracker, pictures):
    """The mouse hand here is the left one. In the picture it is on the right."""

    def run(begin, *, both):
        for seconds in (1, 4, 5):
            tracker.detect(pictures("--"), begin + 1000 * seconds, Handedness.LEFT)
        scene = ["-L"] * 10 + ["RL"] * 20 + ["-L"] * 10
        return [
            tracker.detect(pictures(which), begin + 5033 + 33 * n, Handedness.LEFT, both=both)
            for n, which in enumerate(scene)
        ]

    begin = tracker._last_timestamp
    alone, both = run(begin, both=False), run(begin + 10_000, both=True)
    assert [len(hands) for hands in alone] == [1] * 40
    for one, (first, *_) in zip(alone, both, strict=True):
        assert np.array_equal(one[0].landmarks, first.landmarks)
    sides = ["".join(hand.handedness.value[0] for hand in hands) for hands in both]
    assert sides[:10] == ["L"] * 10
    assert sides[20:30] == ["LR"] * 10, "looked for every eighth picture"
    assert sides[-8:] == ["L"] * 8
    mouse, other = both[25]
    assert other.landmarks[:, 0].max() < 0.5 < mouse.landmarks[:, 0].min()


@pytest.mark.parametrize(
    ("raw", "mirrored", "expected"),
    [("Left", True, "Right"), ("Right", True, "Left"), ("Left", False, "Left"), ("Right", False, "Right")],
)
def test_handedness_follows_the_real_hand(raw, mirrored, expected):
    from yeddin.infrastructure.mediapipe_tracker import resolve_handedness

    assert resolve_handedness(raw, mirrored=mirrored) == expected


@pytest.mark.parametrize(
    ("side", "mirrored", "flipped"),
    [("Right", True, False), ("Left", True, True), ("Right", False, True), ("Left", False, False)],
)
def test_the_picture_is_looked_at_for_a_touch(side, mirrored, flipped):
    """In a mirrored picture a right hand looks as it does to its owner: the thumb is on the left."""
    from yeddin.infrastructure.mediapipe_tracker import look_at

    asked = []

    class Reader:
        def read(self, rgb, landmarks, *, flipped):
            asked.append(flipped)
            return 0.7

    picture = np.zeros((48, 64, 3), np.uint8)
    near = make_hand(extended=POINT, pinch="index", handedness=Handedness(side))
    seen = look_at(near, picture, Reader(), mirrored=mirrored)
    assert (seen.touch, hand_features(seen).contact, asked) == (0.7, 0.7, [flipped])
    assert hand_features(near).contact is None, "nobody has looked"
    assert look_at(make_hand(extended=OPEN), picture, Reader(), mirrored=mirrored).touch == 0.0
    assert len(asked) == 1, "fingers far apart need no look"
