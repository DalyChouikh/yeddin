"""The network that sees whether the fingertips touch: its runner, and what it is shown of the picture."""

import json

import cv2
import numpy as np
import pytest

from yeddin.domain.hand import Landmark
from yeddin.infrastructure.gesture_model import ModelError
from yeddin.infrastructure.touch_model import FORMAT, POINTS_SIZE, TouchModel, as_input, cut_out, points_input

RNG = np.random.default_rng(3)
SHAPE = (56, 56, 3)


def conv(x, kernel, bias, stride):
    """Keras's Conv2D with padding "same", as a loop."""
    size, length = kernel.shape[0], x.shape[1]
    out = -(-length // stride)
    before = max((out - 1) * stride + size - length, 0) // 2
    y = np.zeros((len(x), out, out, kernel.shape[3]))
    for r in range(out):
        for c in range(out):
            for i in range(size):
                for j in range(size):
                    a, b = r * stride + i - before, c * stride + j - before
                    if 0 <= a < length and 0 <= b < length:
                        y[:, r, c] += x[:, a, b] @ kernel[i, j]
    return np.maximum(y + bias, 0)


def weights(*shape):
    return [RNG.normal(0, 0.2, shape).astype(np.float32), RNG.normal(0, 0.1, shape[-1]).astype(np.float32)]


@pytest.fixture
def model_file(tmp_path):
    """Writes a small network with random weights, and changes to its file."""

    def write(**changes):
        parts = {
            "picture": [
                ({"type": "Conv2D", "strides": 4, "padding": "same", "activation": "relu"}, weights(5, 5, 3, 4)),
                ({"type": "Conv2D", "strides": 3, "padding": "same", "activation": "relu"}, weights(3, 3, 4, 2)),
                ({"type": "Flatten"}, []),
            ],
            "points": [({"type": "Dense", "activation": "relu"}, weights(POINTS_SIZE, 5))],
            "end": [({"type": "Dense", "activation": "sigmoid"}, weights(5 * 5 * 2 + 5, 1))],
        }
        pictures = RNG.normal(size=(3, *SHAPE)).astype(np.float32)
        points = RNG.normal(size=(3, POINTS_SIZE)).astype(np.float32)
        first, second = (w for _, w in parts["picture"][:2])
        seen = conv(conv(pictures, *first, 4), *second, 3).reshape(3, -1)
        near = np.maximum(points @ parts["points"][0][1][0] + parts["points"][0][1][1], 0)
        kernel, bias = parts["end"][0][1]
        y = 1 / (1 + np.exp(-(np.concatenate((seen, near), axis=1) @ kernel + bias)))[:, 0]
        spec = {name: [layer | {"weights": len(w)} for layer, w in layers] for name, layers in parts.items()}
        arrays = {
            f"m0_{name}{i}_{j}": a
            for name, layers in parts.items()
            for i, (_, w) in enumerate(layers)
            for j, a in enumerate(w)
        }
        arrays |= {"check_picture": pictures, "check_points": points, "check_y": y.astype(np.float32)}
        arrays["spec"] = json.dumps({"format": FORMAT, "members": 1} | spec | changes.pop("spec", {}))
        path = tmp_path / "touch.npz"
        np.savez(path, **(arrays | changes))
        return path

    return write


def test_the_network_answers_as_keras_would(model_file):
    path = model_file()
    model = TouchModel.load(path)  # checks its own answers
    with np.load(path) as z:
        assert model.predict(z["check_picture"], z["check_points"]) == pytest.approx(z["check_y"], abs=1e-5)


@pytest.mark.parametrize(
    "changes",
    [
        {"check_y": np.zeros(3, np.float32)},
        {"spec": {"format": 2}},
        {"spec": {"members": 2}},
        {"spec": {"end": [{"type": "LSTM", "weights": 0}]}},
    ],
)
def test_a_file_that_is_not_right_is_refused(model_file, changes):
    with pytest.raises(ModelError):
        TouchModel.load(model_file(**changes))


def hand(angle=0.0, scale=100.0, at=(320.0, 240.0)):
    """Pixels: a hand, its palm ``scale`` long, the fingertips' middle at ``at``."""
    p = np.zeros((21, 2))
    p[:, 0] = np.linspace(-0.4, 0.4, 21)
    p[:, 1] = np.linspace(0.2, -0.3, 21)
    p[Landmark.WRIST], p[Landmark.MIDDLE_MCP] = (0.1, 1.5), (0.1, 0.5)
    p[Landmark.THUMB_TIP], p[Landmark.INDEX_TIP] = (-0.1, 0.0), (0.1, 0.0)
    c, s = np.cos(angle), np.sin(angle)
    return p @ np.array([[c, s], [-s, c]]) * scale + at


def picture(points):
    """Red at the thumb's tip, green at the index's."""
    image = np.full((480, 640, 3), 40, np.uint8)
    for tip, colour in ((Landmark.THUMB_TIP, (250, 0, 0)), (Landmark.INDEX_TIP, (0, 250, 0))):
        x, y = (round(v) for v in points[tip])
        cv2.circle(image, (x, y), max(2, round(np.linalg.norm(points[0] - points[9]) * 0.05)), colour, -1)
    return image


@pytest.mark.parametrize(("angle", "scale"), [(0.0, 100.0), (0.8, 100.0), (-2.0, 60.0), (0.3, 220.0)])
def test_every_hand_is_cut_out_upright_and_as_large(angle, scale):
    points = hand(angle, scale)
    cut = cut_out(picture(points), points, flipped=False)
    assert cut.shape == (96, 96, 3)
    for colour, x in ((0, 39.5), (1, 55.5)):  # 0.2 palm lengths apart are 16 pixels
        rows, columns = np.nonzero(cut[..., colour] > 150)
        assert columns.mean() == pytest.approx(x, abs=1.5)
        assert rows.mean() == pytest.approx(47.5, abs=1.5)


def test_a_left_hand_is_shown_as_a_right_one():
    points = hand(0.4)
    seen = picture(points)
    mirrored = points * (-1, 1) + (639, 0)
    right, left = cut_out(seen, points, flipped=False), cut_out(seen[:, ::-1].copy(), mirrored, flipped=True)
    assert np.abs(right.astype(int) - left).max() <= 6
    depth = np.linspace(-20, 30, 21)
    of_right, of_left = (points_input(p, depth, flipped=f) for p, f in ((points, False), (mirrored, True)))
    assert of_right.shape == (POINTS_SIZE,)
    assert of_right == pytest.approx(of_left, abs=1e-5)


@pytest.mark.parametrize("at", [(0.0, 0.0), (639.0, 479.0), (-300.0, 200.0), (2000.0, 2000.0)])
def test_fingertips_at_the_edge_or_outside_the_picture_are_no_problem(at):
    points = hand(at=at)
    assert cut_out(picture(hand()), points, flipped=False).shape == (96, 96, 3)


def test_the_light_hardly_changes_what_the_network_sees():
    points = hand()
    cut = cut_out(picture(points), points, flipped=False)
    x, dark = as_input(cut), as_input(np.asarray(cut * 0.6, np.uint8))
    assert x.shape == SHAPE
    assert abs(float(x.mean())) < 1e-4
    assert np.corrcoef(x.ravel(), dark.ravel())[0, 1] > 0.99


def test_it_reads_a_hand_of_the_tracker(model_file):
    points = hand()
    landmarks = np.concatenate((points / (640, 480), np.zeros((21, 1))), axis=1).astype(np.float32)
    assert 0 <= TouchModel.load(model_file()).read(picture(points), landmarks, flipped=False) <= 1
