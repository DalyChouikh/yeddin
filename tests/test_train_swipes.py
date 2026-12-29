"""What tools/train_swipes.py does to the examples before Keras sees them."""

import itertools
import json
from pathlib import Path

import numpy as np
import pytest
import train_swipes
from build_dataset import SWIPE_DIRECTIONS

import yeddin
from handmaker import POINT, make_hand
from yeddin.domain.features import MOTION_STEPS, POSE_SIZE
from yeddin.domain.hand import Landmark
from yeddin.infrastructure.bundled_models import MOTION_MODEL

CLASSES = ["none", "swipe_left", "swipe_right", "swipe_up", "swipe_down"]
MIRROR = np.array([0, 2, 1, 3, 4])


def _moving(dx: float, n: int = 40) -> np.ndarray:
    """``n`` hands that move by ``dx`` palm lengths."""
    x = np.zeros((n, MOTION_STEPS, 21, 3), np.float32)
    x[..., 0] = np.linspace(0, dx, MOTION_STEPS)[None, :, None]
    return x.reshape(n, MOTION_STEPS, POSE_SIZE)


def test_a_mirrored_swipe_goes_the_other_way() -> None:
    left = np.full(40, 1)
    x, y = train_swipes.changed(_moving(-2.0), left, MIRROR, np.random.default_rng(0))
    moved = x.reshape(40, MOTION_STEPS, 21, 3)[..., 0].mean(axis=2)
    assert set(y.tolist()) == {1, 2}
    assert ((moved[:, -1] - moved[:, 0] > 0) == (y == 2)).all()
    assert (np.abs(moved[:, -1] - moved[:, 0]) > 1.5).all()


def test_rare_classes_count_more_and_left_as_much_as_right() -> None:
    y = np.repeat(np.arange(5), [800, 30, 50, 40, 80])
    w = train_swipes.weights(y, MIRROR)
    assert w[1] == w[2] == pytest.approx(1000 / 5 / 40)
    assert w[0] == pytest.approx(1000 / 5 / 800)
    assert w[3] == pytest.approx(2 * w[4])


def test_what_strangers_do_is_none_and_lent_swipes_count_as_much_as_recorded_ones(tmp_path: Path) -> None:
    own, strangers, lent = tmp_path / "own.npz", tmp_path / "strangers.npz", tmp_path / "lent.npz"
    meta = json.dumps({"motion_classes": CLASSES})
    np.savez(own, motion_x=_moving(1, 3), motion_y=np.array([2, 0, 2]), motion_group=["a/s/x"] * 3, meta=meta)
    np.savez(strangers, motion_x=_moving(1, 2))
    np.savez(lent, motion_x=_moving(1, 7), motion_y=np.array([2, 2, 2, 2, 2, 2, 0]), motion_group=["a/s/x"] * 7)
    x, y, counts, found = train_swipes.load(train_swipes.Sources(own, strangers, lent))
    assert (len(x), y.tolist(), found["motion_classes"]) == (12, [2, 0, 2, 0, 0, 2, 2, 2, 2, 2, 2, 0], CLASSES)
    assert counts[[0, 2]].sum() == pytest.approx(counts[5:11].sum())
    assert len({float(c) for c in counts[y == 0]}) == 1
    alone = train_swipes.load(train_swipes.Sources(own))[2]
    assert counts[y == 2].sum() == pytest.approx(train_swipes.LENT * alone[[0, 2]].sum())


def test_further_with_flicks_of_the_finger(tmp_path: Path) -> None:
    """The drawn flicks count FINGER times as much as the recorded ones, and what is close to a flick as much as a
    flick; what strangers do counts STRANGERS times as much as in the first training."""
    own, strangers, finger = tmp_path / "own.npz", tmp_path / "strangers.npz", tmp_path / "finger.npz"
    y, meta = np.array([1, 2, 3, 4, 0, 0]), json.dumps({"motion_classes": CLASSES})
    np.savez(own, motion_x=_moving(1, 6), motion_y=y, motion_group=["a/s/x"] * 6, meta=meta)
    np.savez(strangers, motion_x=_moving(1, 2))
    np.savez(finger, motion_x=_moving(1, 10), motion_y=np.array([1, 2, 3, 4, 1, 2, 3, 4, 0, 0]))
    first = train_swipes.load(train_swipes.Sources(own, strangers))[2]
    found = train_swipes.load(train_swipes.Sources(own, strangers, None, finger, tmp_path / "model.npz"))
    counts = found[2]
    assert (len(found[0]), len(found[1])) == (18, 18)
    assert counts[6:8].tolist() == pytest.approx((train_swipes.STRANGERS * first[6:8]).tolist())
    assert counts[8:16].sum() == pytest.approx(train_swipes.FINGER * first[:4].sum())
    assert len({float(c) for c in counts[8:]}) == 1


def test_the_networks_to_train_further_are_read_layer_by_layer() -> None:
    model = Path(yeddin.__file__).parent / "models" / MOTION_MODEL.filename
    layers = train_swipes.weights_in(model, 1)
    assert [len(layer) for layer in layers] == [2, 2, 0, 2, 0, 0, 2, 2]
    assert layers[0][0].shape[1] == POSE_SIZE
    assert not np.array_equal(layers[0][0], train_swipes.weights_in(model, 0)[0][0])


def test_a_hand_that_swings_back_counts_more(tmp_path: Path) -> None:
    own, groups = tmp_path / "own.npz", ["a/s/swipe_up/1/wound1", "a/s/fist/move", "a/s/swipe_up/1/winding2"]
    meta = json.dumps({"motion_classes": CLASSES})
    np.savez(own, motion_x=_moving(1, 3), motion_y=np.array([3, 0, 0]), motion_group=groups, meta=meta)
    counts = train_swipes.load(train_swipes.Sources(own))[2]
    assert counts[2] == pytest.approx(train_swipes.SWINGS * counts[1])


def test_the_check_of_the_file_flicks_in_the_four_directions(tmp_path: Path) -> None:
    assert train_swipes.check_inputs(None).shape == (32, MOTION_STEPS, POSE_SIZE)
    hand = make_hand(extended=POINT).landmarks
    hand = hand / np.linalg.norm(hand[Landmark.MIDDLE_MCP] - hand[Landmark.WRIST])
    still = np.tile(hand.reshape(1, 1, POSE_SIZE), (64, MOTION_STEPS, 1))
    np.savez(tmp_path / "strangers.npz", motion_x=still)
    x = train_swipes.check_inputs(tmp_path / "strangers.npz")
    tip = x.reshape(32, MOTION_STEPS, 21, 3)[:, :, Landmark.INDEX_TIP, :2]
    went = tip[:, -1] - tip[:, 0]
    for k, way in enumerate(itertools.islice(itertools.cycle(SWIPE_DIRECTIONS.values()), 32)):
        assert went[k] @ way > 0.9
