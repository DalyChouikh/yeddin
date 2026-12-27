"""Trains the network that sees whether the thumb touches the index (yeddin.infrastructure.touch_model), on this
computer, without a graphics card, in about 10 minutes.

    pip install keras "jax[cpu]"
    python tools/train_touch.py hands.npz --out yeddin_touch.npz

hands.npz comes from tools/render_hands.py: pictures of a 3-D hand, for which it is known exactly whether the fingers
touch. That can't be labelled in photos: seen from the front, a gap of a few millimetres can't be made out by eye.

Nobody's photos are used. Those of 30 people of IPN Hand, pointing and zooming, were tried as well: no better on anybody
else (docs/DIFFICULTIES.md, 2026-12-26).
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt
from photo import smear
from train_swipes import keras_on_jax

from yeddin.infrastructure.touch_model import FORMAT, POINTS_SIZE, TouchModel, as_input, points_input

Array = npt.NDArray[Any]
STEPS, BATCH, NETWORKS, RATE, DECAY, SMOOTHING = 3000, 128, 4, 2e-3, 2e-3, 0.03
TOUCHING, NEAR, FAR = 0.008, 0.03, 0.35  # palm lengths; what is between the first two is left out
#: How often each kind of example is shown.
SHARES = {"touch": 0.45, "near": 0.40, "far": 0.15}
_CHECKED = 24  # pictures for the file's check of itself


@dataclass(frozen=True)
class Examples:
    cut: Array  # (n, 96, 96, 3), RGB
    points: Array  # (n, 21, 3): the hand's points in the frame of the cut-out, in palm lengths
    of: dict[str, Array]  # which of them are of each kind


# ------------------------------------------------------------------------------------------------ examples
def in_frame(landmarks: Array, size: tuple[int, int], *, flipped: bool) -> Array:
    """The points as the network gets them, without the differences between fingertips."""
    width, height = size
    given = points_input(landmarks[:, :2] * (width, height), landmarks[:, 2] * width, flipped=flipped)
    return given[:63].reshape(21, 3)


def rendered(path: Path) -> Examples:
    with np.load(path) as z:
        cut, landmarks, gap = z["cut"], z["landmarks"], z["gap"]
    points = np.array([in_frame(p, (640, 480), flipped=False) for p in landmarks])
    near = (gap > NEAR) & (gap < FAR)
    kinds = {"touch": gap < TOUCHING, "near": near, "far": gap >= FAR}
    return Examples(cut, points, {k: np.flatnonzero(m) for k, m in kinds.items()})


# ------------------------------------------------------------------------------------------------ changed copies
def _marked(cut: Array, rng: np.random.Generator) -> Array:
    """Something thin or small before the fingers: a cable, a ring, a pen."""
    cut, size = cut.copy(), len(cut)
    at = rng.normal(size / 2, 25, (2, 2)).astype(int)
    if rng.random() < 0.6:
        for _ in range(rng.integers(1, 4)):
            x, y = (int(v) for v in rng.normal(size / 2, 24, 2))
            colour = (cut[y % size, x % size] * 0.6 + rng.uniform(0, 100, 3)).clip(0, 255).tolist()
            cv2.circle(cut, (x, y), int(rng.integers(4, 9)), colour, -1 if rng.random() < 0.6 else 1)
    else:
        colour = (cut.mean(axis=(0, 1)) + rng.normal(40, 40, 3)).clip(0, 255).tolist()
        cv2.line(cut, at[0].tolist(), at[1].tolist(), colour, int(rng.integers(1, 3)))
    return cut


def changed(cut: Array, rng: np.random.Generator) -> Array:
    """The same fingertips by another camera, in another light, cut out a little beside them."""
    if rng.random() < 0.35:
        cut = _marked(cut, rng)
    middle = ((len(cut) - 1) / 2,) * 2
    move = cv2.getRotationMatrix2D(middle, np.degrees(rng.normal(0, 0.22)), float(np.exp(rng.normal(0, 0.13))))
    move[:, 2] += rng.normal(0, 6.4, 2)
    x = cv2.warpAffine(cut, move, cut.shape[:2], borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    if rng.random() < 0.45:
        x = cv2.GaussianBlur(x, (0, 0), rng.uniform(0.55, 2.8))
    if rng.random() < 0.2:
        x = cv2.filter2D(x, -1, smear(int(rng.integers(4, 14)), rng.uniform(0, 180)))
    x = 255 * np.clip(x / 255, 0, 1) ** np.exp(rng.normal(0, 0.3))
    x = x * np.exp(rng.normal(0, 0.12, 3) + rng.normal(0, 0.2)) + rng.normal(0, rng.uniform(0, 9), x.shape)
    if rng.random() < 0.1:
        x[...] = x.mean(axis=2, keepdims=True)
    return np.clip(x, 0, 255).astype(np.uint8)


def given(points: Array) -> Array:
    """(n, 21, 3) -> what the network gets of the points."""
    p = np.clip(points, -4, 4)
    index, middle = p[:, 4] - p[:, 8], p[:, 4] - p[:, 12]
    gaps = 2 * np.linalg.norm(index[:, :2], axis=1), 2 * np.linalg.norm(index, axis=1)
    return np.concatenate((p.reshape(len(p), 63), index, middle, np.stack(gaps, axis=1)), axis=1).astype(np.float32)


def batch(examples: Examples, seed: int, step: int) -> tuple[list[Array], Array]:
    rng = np.random.default_rng((seed, step))
    kinds = rng.choice(list(SHARES), BATCH, p=list(SHARES.values()))
    pictures, points = [], []
    for kind in kinds:
        i = rng.choice(examples.of[str(kind)])
        cut, p = examples.cut[i], examples.points[i] + rng.normal(0, 0.012, (21, 3)) * (1, 1, 2)
        if rng.random() < 0.08:  # MediaPipe sometimes takes a right hand for a left one
            cut, p = cut[:, ::-1], p * (-1, 1, 1)
        pictures.append(as_input(changed(cut, rng)))
        points.append(p)
    return [np.stack(pictures), given(np.array(points))], (kinds == "touch").astype(np.float32)[:, None]


# ------------------------------------------------------------------------------------------------ the networks
def network() -> Any:
    import keras
    from keras import layers

    picture, points = keras.Input((56, 56, 3)), keras.Input((POINTS_SIZE,))
    x = picture
    for filters, size, stride in ((12, 5, 2), (24, 3, 2), (32, 3, 1), (32, 3, 2)):
        x = layers.Conv2D(filters, size, strides=stride, padding="same", activation="relu")(x)
    x = layers.Dense(48, activation="relu")(layers.Dropout(0.2)(layers.Flatten()(x)))
    p = layers.Dense(48, activation="relu")(layers.Dropout(0.1)(points))
    both = layers.Dropout(0.2)(layers.Concatenate()([x, p]))
    touch = layers.Dense(1, activation="sigmoid")(layers.Dense(32, activation="relu")(both))
    return keras.Model([picture, points], touch)


def train(folder: Path, seed: int) -> Path:
    """One network, trained on what ``main`` put into ``folder``."""
    import keras

    cv2.setNumThreads(1)
    examples = _loaded(folder / "rendered")
    keras.utils.set_random_seed(seed)
    model, start = network(), time.perf_counter()
    rate = keras.optimizers.schedules.CosineDecay(RATE, STEPS)
    model.compile(
        keras.optimizers.AdamW(rate, weight_decay=DECAY), keras.losses.BinaryCrossentropy(label_smoothing=SMOOTHING)
    )
    with ThreadPoolExecutor(1) as pool:
        ahead = [pool.submit(batch, examples, seed, k) for k in range(4)]
        for step in range(STEPS):
            model.train_on_batch(*ahead.pop(0).result())
            ahead.append(pool.submit(batch, examples, seed, step + 4))
            if step % 500 == 0:
                print(f"network {seed}: step {step}, {time.perf_counter() - start:.0f} s", flush=True)
    path = folder / f"{seed}.keras"
    model.save(path)
    return path


def _loaded(path: Path) -> Examples:
    with np.load(path.with_suffix(".npz")) as z:
        of = {k.removeprefix("of "): z[k] for k in z.files if k.startswith("of ")}
        points = z["points"]
    return Examples(np.load(path.with_suffix(".cut.npy"), mmap_mode="r"), points, of)


def _saved(examples: Examples, path: Path) -> None:
    np.save(path.with_suffix(".cut.npy"), examples.cut)
    np.savez(path.with_suffix(".npz"), points=examples.points, **{f"of {k}": w for k, w in examples.of.items()})


# ------------------------------------------------------------------------------------------------ the app's file
def _branches(model: Any) -> dict[str, list[Any]]:
    """The layers that do something, by the branch they are in."""
    kinds = [(type(layer).__name__, layer) for layer in model.layers]
    dense = [layer for kind, layer in kinds if kind == "Dense"]
    picture = [layer for kind, layer in kinds if kind in {"Conv2D", "Flatten"}]
    points = next(layer for layer in dense if layer.kernel.shape[0] == POINTS_SIZE)
    seen, *end = [layer for layer in dense if layer is not points]
    return {"picture": [*picture, seen], "points": [points], "end": end}


def write(models: list[Any], check: tuple[Array, Array], out: Path) -> None:
    """The networks as the app reads them, with ``check``'s answers by Keras."""
    spec: dict[str, Any] = {"format": FORMAT, "members": len(models)}
    arrays: dict[str, Array] = {}
    for m, model in enumerate(models):
        for part, layers in _branches(model).items():
            spec[part] = []
            for i, layer in enumerate(layers):
                weights = layer.get_weights()
                entry = {"type": type(layer).__name__, "weights": len(weights)}
                if weights:
                    entry["activation"] = layer.activation.__name__
                if entry["type"] == "Conv2D":
                    entry |= {"strides": int(layer.strides[0]), "padding": layer.padding}
                spec[part].append(entry)
                arrays |= {f"m{m}_{part}{i}_{j}": w.astype(np.float16) for j, w in enumerate(weights)}
                layer.set_weights([w.astype(np.float16).astype(np.float32) for w in weights])
    seen = [c.astype(np.float32) for c in check]
    answers = np.mean([model.predict(seen, verbose=0)[:, 0] for model in models], axis=0)
    arrays |= {"check_picture": check[0], "check_points": check[1], "check_y": answers.astype(np.float32)}
    np.savez_compressed(out, spec=json.dumps(spec), **arrays)
    TouchModel.load(out)  # refuses a file whose answers aren't Keras's


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("hands", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    keras_on_jax(NETWORKS)
    examples = rendered(args.hands)
    rng = np.random.default_rng(0)
    some = np.concatenate([rng.choice(examples.of[k], _CHECKED // 2) for k in ("touch", "near")])
    check = np.stack([as_input(c) for c in examples.cut[some]]).astype(np.float16), given(examples.points[some])
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        _saved(examples, folder / "rendered")
        with ProcessPoolExecutor(NETWORKS, multiprocessing.get_context("spawn")) as pool:
            paths = list(pool.map(partial(train, folder), range(NETWORKS)))
        import keras

        write([keras.models.load_model(p, compile=False) for p in paths], check, args.out)
    print(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
