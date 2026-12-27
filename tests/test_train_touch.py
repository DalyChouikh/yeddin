"""What tools/train_touch.py shows the network that sees touching fingertips."""

import cv2
import numpy as np
import pytest
import train_touch
from train_touch import SHARES, Examples

from yeddin.infrastructure.touch_model import POINTS_SIZE, points_input

RNG = np.random.default_rng(5)


def test_the_network_is_trained_on_what_the_app_gives_it() -> None:
    size = 640, 480
    landmarks = RNG.normal(0.5, 0.1, (4, 21, 3)).astype(np.float32)
    points = np.array([train_touch.in_frame(p, size, flipped=True) for p in landmarks])
    app = [points_input(p[:, :2] * size, p[:, 2] * size[0], flipped=True) for p in landmarks]
    assert train_touch.given(points) == pytest.approx(np.array(app), abs=1e-5)


def test_every_kind_is_shown_and_labelled() -> None:
    """Each kind of example has its own grey here, so the pictures tell what was drawn."""
    cut = np.repeat(np.arange(3, dtype=np.uint8), 10)[:, None, None, None] + np.zeros((1, 96, 96, 3), np.uint8)
    of = {kind: np.arange(10 * k, 10 * k + 10) for k, kind in enumerate(SHARES)}
    examples = Examples(cut, RNG.normal(size=(30, 21, 3)), of)
    (pictures, points), touch = train_touch.batch(examples, 0, 0)
    assert pictures.shape == (train_touch.BATCH, 56, 56, 3)
    assert points.shape == (train_touch.BATCH, POINTS_SIZE)
    assert float(touch.mean()) == pytest.approx(SHARES["touch"], abs=0.15)
    (again, _), _ = train_touch.batch(examples, 0, 0)
    assert np.array_equal(pictures, again)


def test_a_changed_picture_still_shows_the_same() -> None:
    cut = np.zeros((96, 96, 3), np.uint8)
    cv2.circle(cut, (48, 48), 24, (220, 170, 140), -1)
    changed = np.array([train_touch.changed(cut, np.random.default_rng(k)) for k in range(40)])
    assert changed.dtype == np.uint8
    middles, corners = changed[:, 40:56, 40:56].mean(axis=(1, 2, 3)), changed[:, :8, :8].mean(axis=(1, 2, 3))
    assert (middles > corners).mean() > 0.9
