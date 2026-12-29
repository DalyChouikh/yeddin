"""Flicks of the finger alone (tools/finger_flicks.py)."""

from collections import Counter

import finger_flicks
import numpy as np
import pytest
from build_dataset import MOTION_CLASSES, SWIPE_DIRECTIONS

from test_drawn_flicks import HAND
from yeddin.application.gesture_recognition import KNUCKLES
from yeddin.domain.features import MOTION_STEPS, POSE_SIZE
from yeddin.domain.hand import Landmark


@pytest.mark.parametrize("draw", [finger_flicks.by_finger, finger_flicks.by_arm])
@pytest.mark.parametrize("label", list(SWIPE_DIRECTIONS))
def test_the_fingertip_goes_its_way(label, draw):
    done, way = np.linspace(0, 1, MOTION_STEPS), SWIPE_DIRECTIONS[label]
    for seed in range(20):
        moved = draw(HAND, label, done, np.random.default_rng(seed))
        went = moved[-1] - moved[0]
        assert went[Landmark.INDEX_TIP, :2] @ way > 0.5
        if draw is finger_flicks.by_finger:
            palm = np.linalg.norm(went[KNUCKLES, :2].mean(axis=0))
            assert palm < 0.6 * np.linalg.norm(went[Landmark.INDEX_TIP]), "the finger does most of it"


def test_the_finger_keeps_its_length_when_it_flicks_to_the_side():
    moved = finger_flicks.by_finger(HAND, "swipe_left", np.linspace(0, 1, MOTION_STEPS), np.random.default_rng(0))
    long = np.linalg.norm((moved[:, Landmark.INDEX_TIP] - moved[:, Landmark.INDEX_MCP])[:, :2], axis=1)
    assert np.ptp(long) < 0.05 * long[0]


def test_what_each_kind_has_done_when_the_window_ends():
    done = {
        k: np.array([finger_flicks.progress(k, np.random.default_rng(s))[0] for s in range(200)])
        for k in finger_flicks._KINDS
    }
    lately = done[finger_flicks.FLICK][:, -8:].max(axis=1)  # a quick one may be on its way back already
    assert lately.min() > 0.8
    assert done[finger_flicks.BACK][:, -1].max() < 0.5
    assert np.median(np.abs(done[finger_flicks.BEFORE][:, -1])) < 0.05  # home, most of them


def test_only_flicks_are_swipes():
    x, y, groups = finger_flicks.drawn(HAND[None], 200, seed=1)
    assert x.shape == (200, MOTION_STEPS, POSE_SIZE)
    for name, group in zip(y, groups, strict=True):
        _, label, kind = group.split("/")
        assert MOTION_CLASSES[name] == (label if kind == finger_flicks.FLICK else "none")
    assert min(Counter(y.tolist()).values()) > 10
