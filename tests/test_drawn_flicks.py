"""Flicks drawn from a formula (tools/drawn_flicks.py)."""

import drawn_flicks
import numpy as np
import pytest
from build_dataset import MOTION_CLASSES, NONE, NOT_QUICK, QUICK, RUN_UP, SWIPE_DIRECTIONS, WINDING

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
    kinds = [k for k in drawn_flicks._KINDS if k != RUN_UP]
    ends = {
        k: [drawn_flicks.progress(k, "swipe_left", np.random.default_rng(s))[-1] for s in range(200)] for k in kinds
    }
    assert min(ends[drawn_flicks.FLICK]) > 0.9
    assert max(ends[WINDING]) < 0.2
    assert max(ends[drawn_flicks.BACK]) < 0.65


def test_a_run_up_goes_all_the_way_down_and_comes_back_up() -> None:
    for seed in range(100):
        done = drawn_flicks.run_up(np.random.default_rng(seed))
        assert done.min() < 0.15
        assert done[-1] > 0.5
        assert done.max() <= 1 + 1e-9


def test_only_the_pace_tells_a_flick_up_from_a_hand_coming_back_up() -> None:
    x, y, groups = drawn_flicks.drawn(HAND[None], 400, seed=1)
    like = np.array([drawn_flicks.up_again(w) for w in x.reshape(-1, MOTION_STEPS, 21, 3).astype(np.float64)])
    flicks, backs = groups == f"drawn/swipe_up/{RUN_UP}", groups == "drawn/swipe_down/back"
    assert flicks.any()
    assert backs.any()
    assert (y[flicks] == MOTION_CLASSES.index("swipe_up")).all()
    assert (y[backs] == MOTION_CLASSES.index(NONE)).all()
    assert like[flicks].min() > QUICK - 0.1
    assert like[backs].max() < NOT_QUICK + 0.1
