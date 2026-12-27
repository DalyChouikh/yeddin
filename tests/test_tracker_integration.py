"""Runs the real MediaPipe model (downloaded once into the user's model cache)."""

import numpy as np
import pytest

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


def test_no_hand_in_blank_image(tracker):
    frame = np.full((480, 640, 3), 127, np.uint8)
    assert tracker.detect(frame, 1) == ()


def test_repeated_timestamps_are_tolerated(tracker):
    frame = np.zeros((240, 320, 3), np.uint8)
    tracker.detect(frame, 10)
    tracker.detect(frame, 10)  # would raise inside MediaPipe without the guard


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
