"""Flicks drawn from a formula (tools/drawn_flicks.py)."""

import drawn_flicks
import numpy as np
import pytest
from build_dataset import SWIPE_DIRECTIONS, WINDING

from handmaker import POINT, make_hand
from yeddin.domain.features import MOTION_STEPS
from yeddin.domain.hand import Landmark

HAND = np.repeat(make_hand(extended=POINT).landmarks[None].astype(np.float64), MOTION_STEPS, axis=0)
HAND = (HAND - HAND[:, :1]) / np.linalg.norm(HAND[0, Landmark.MIDDLE_MCP] - HAND[0, Landmark.WRIST])


@pytest.mark.parametrize("label", list(SWIPE_DIRECTIONS))
def test_a_flick_moves_the_fingertip_its_way(label: str) -> None:
    for seed in range(20):
        rng = np.random.default_rng(seed)
        moved = drawn_flicks.flicked(HAND, label, np.linspace(0, 1, MOTION_STEPS), rng)
        went = moved[-1, Landmark.INDEX_TIP, :2] - moved[0, Landmark.INDEX_TIP, :2]
        assert went @ SWIPE_DIRECTIONS[label] > 0.9


def test_the_hand_keeps_its_size() -> None:
    moved = drawn_flicks.turned(HAND, np.linspace(-1, 1, MOTION_STEPS), axis=0)
    fingers = np.linalg.norm(moved[:, Landmark.INDEX_TIP] - moved[:, Landmark.INDEX_MCP], axis=1)
    assert np.allclose(fingers, fingers[0])


def test_what_each_kind_has_done_when_the_window_ends() -> None:
    ends = {
        k: [drawn_flicks.progress(k, np.random.default_rng(s))[-1] for s in range(200)] for k in drawn_flicks._KINDS
    }
    assert min(ends[drawn_flicks.FLICK]) > 0.9
    assert max(ends[WINDING]) < 0.2
    assert max(ends[drawn_flicks.BACK]) < 0.65
