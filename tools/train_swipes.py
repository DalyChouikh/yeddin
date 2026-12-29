"""Trains the swipe model on this computer, without a graphics card.

    pip install keras "jax[cpu]" scipy
    python tools/train_swipes.py DATASET --strangers NONE.npz --lent LENT.npz --out yeddin_motion.npz

DATASET is what tools/build_dataset.py writes: the recorded swipes, and what isn't one. NONE is what
`tools/strangers.py --windows` writes: other people who only move a pointing hand. Without them, the model takes such
movements for swipes several times a minute. LENT is what `tools/other_hands.py --train` writes: the recorded swipes
done by the hands of those people. Without it, the model ignores every hand it doesn't know (docs/DIFFICULTIES.md,
2026-12-25).

    python tools/train_swipes.py DATASET --strangers NONE.npz --lent LENT.npz --finger FINGER.npz --further MODEL.npz

trains the networks of MODEL further, with flicks of the finger alone (`tools/finger_flicks.py`), and keeps a part of
what they were (``KEPT``). The model in the app was made like this from the one of version 1.9.1.

The networks and the random changes are those of notebooks/train_gestures.ipynb, where the first models were trained.
Two things differ: the changed copies are made as they are needed instead of all being held in memory, and the learning
rate falls during the training, so that 12 rounds do instead of 60.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from build_dataset import SWIPE_DIRECTIONS, WINDING, ease, ending
from drawn_flicks import flicked

from yeddin.domain.features import FEATURES_VERSION, MOTION_SECONDS, MOTION_STEPS, POSE_SIZE

Array = npt.NDArray[Any]
COPIES, EPOCHS, RATE, BATCH, SEED = 2, 12, 2e-3, 256, 100
LENT = 2.0  # with lent swipes, all swipes together count this many times as much as without; half of it is theirs
#: A hand that swings back before a swipe looks most like a swipe the other way, and is 7% of "none". Counted once, the
#: networks still took one in six of the swings before an up swipe for a down swipe.
SWINGS = 4.0
#: Trained further: rounds, learning rate, changed copies, and the share of the old weights that is kept.
MORE_EPOCHS, MORE_RATE, MORE_COPIES, KEPT = 4, 3e-4, 0, 0.2
#: Then the flicks of the finger count this many times as much as the recorded swipes, and what strangers do as much as
#: in the first training. With 1 instead of 5 for these, it saw 13 swipes in 11 minutes of strangers instead of 1.
FINGER, STRANGERS = 2.0, 5.0
TURNS, SIZE, NOISE = (20, 20, 15), 0.1, 0.02  # degrees around x, y and z; share; palm lengths


@dataclass(frozen=True, slots=True)
class Sources:
    dataset: Path
    strangers: Path | None = None
    lent: Path | None = None
    finger: Path | None = None
    further: Path | None = None


def load(sources: Sources) -> tuple[Array, Array, Array, dict[str, Any]]:
    """Inputs, classes, how much each example counts, and what the dataset says about itself."""
    with np.load(sources.dataset) as z:
        meta = json.loads(str(z["meta"]))
        xs, ys = [z["motion_x"].astype(np.float16)], [z["motion_y"].astype(int)]
        swinging = [ending(z["motion_group"], WINDING)]
    none = meta["motion_classes"].index("none")
    by_class = weights(ys[0], mirrored(meta["motion_classes"]))
    swipes = int((ys[0] != none).sum())
    share = [1.0]
    if sources.strangers:
        with np.load(sources.strangers) as z:
            xs.append(z["motion_x"].astype(np.float16))
        ys.append(np.full(len(xs[-1]), none))
        swinging.append(np.zeros(len(xs[-1]), bool))
        share.append(STRANGERS if sources.further else 1.0)
    if sources.lent:
        with np.load(sources.lent) as z:
            xs.append(z["motion_x"].astype(np.float16))
            ys.append(z["motion_y"].astype(int))
            swinging.append(ending(z["motion_group"], WINDING))
        share = [LENT / 2, *share[1:], LENT / 2 * swipes / max(1, int((ys[-1] != none).sum()))]
    counts = [
        np.where(y == none, s if (y == none).all() else 1.0, s) * by_class[y] for y, s in zip(ys, share, strict=True)
    ]
    if sources.finger:
        with np.load(sources.finger) as z:
            xs.append(z["motion_x"].astype(np.float16))
            ys.append(z["motion_y"].astype(int))
        swinging.append(np.zeros(len(xs[-1]), bool))
        # what is close to a flick counts as much as a flick: with less, the way back was taken for one more often
        each = FINGER * swipes / max(1, int((ys[-1] != none).sum())) * np.delete(by_class, none).mean()
        counts.append(np.full(len(xs[-1]), each))
    counted = np.concatenate(counts) * np.where(np.concatenate(swinging), SWINGS, 1.0)
    return np.concatenate(xs), np.concatenate(ys), counted.astype(np.float32), meta


def mirrored(classes: list[str]) -> Array:
    """The class of each class's mirror image."""
    other = {"swipe_left": "swipe_right", "swipe_right": "swipe_left"}
    return np.array([classes.index(other.get(c, c)) for c in classes])


def turns(n: int, rng: np.random.Generator) -> Array:
    """(n, 3, 3) small random rotations."""
    x, y, z = (rng.uniform(-np.radians(a), np.radians(a), n) for a in TURNS)
    one, zero = np.ones(n), np.zeros(n)

    def matrix(*rows: tuple[Array, Array, Array]) -> Array:
        return np.stack([np.stack(r, -1) for r in rows], -2)

    around_x = matrix((one, zero, zero), (zero, np.cos(x), -np.sin(x)), (zero, np.sin(x), np.cos(x)))
    around_y = matrix((np.cos(y), zero, np.sin(y)), (zero, one, zero), (-np.sin(y), zero, np.cos(y)))
    around_z = matrix((np.cos(z), -np.sin(z), zero), (np.sin(z), np.cos(z), zero), (zero, zero, one))
    return np.asarray(around_z @ around_y @ around_x, np.float32)


def changed(x: Array, y: Array, mirror: Array, rng: np.random.Generator) -> tuple[Array, Array]:
    """The same movements by a hand held and measured a little differently, half of them mirrored."""
    n = len(x)
    points = np.einsum("nij,nfkj->nfki", turns(n, rng), x.reshape(n, MOTION_STEPS, -1, 3))
    points *= rng.uniform(1 - SIZE, 1 + SIZE, n).astype(np.float32)[:, None, None, None]
    points += rng.normal(0, NOISE, points.shape).astype(np.float32)
    flip = rng.random(n) < 0.5
    points[flip, ..., 0] *= -1
    return points.reshape(x.shape), np.where(flip, mirror[y], y)


def weights(y: Array, mirror: Array) -> Array:
    """Rare classes count more; left and right are as rare as each other, because half of the copies are mirrored.
    ``y`` is without the strangers: counted with them, swipes weighed so much more that the hand coming back in a row
    of swipes was taken for one more often."""
    counts = np.bincount(y, minlength=len(mirror))
    return np.asarray(len(y) / (len(mirror) * np.maximum((counts + counts[mirror]) / 2, 1)), np.float32)


def network(classes: int) -> Any:
    import keras
    from keras import layers

    return keras.Sequential(
        [
            layers.Input((MOTION_STEPS, POSE_SIZE)),
            layers.Conv1D(64, 3, padding="same", activation="relu"),
            layers.Conv1D(64, 3, padding="same", activation="relu"),
            layers.MaxPooling1D(2),
            layers.Conv1D(96, 3, padding="same", activation="relu"),
            layers.GlobalAveragePooling1D(),
            layers.Dropout(0.3),
            layers.Dense(64, activation="relu"),
            layers.Dense(classes, activation="softmax"),
        ]
    )


def store(sources: Sources, folder: Path) -> list[str]:
    """The examples, once in ``folder`` for all networks: in each process they took two gigabytes. Returns the
    names of the classes."""
    x, y, counts, meta = load(sources)
    for name, array in (("x", x), ("y", y), ("counts", counts)):
        np.save(folder / f"{name}.npy", array)
    return list(meta["motion_classes"])


def weights_in(model: Path, seed: int) -> list[list[Array]]:
    """What one of the networks in ``model`` has learned, layer by layer."""
    with np.load(model) as z:
        spec = json.loads(str(z["spec"]))
        return [
            [z[f"m{seed % spec['members']}_layer{i}_{j}"] for j in range(layer["weights"])]
            for i, layer in enumerate(spec["layers"])
        ]


def train(folder: Path, names: list[str], further: Path | None, seed: int) -> Path:
    """One network, saved in ``folder``."""
    import keras

    started = time.time()
    x, y, counts = (np.load(folder / f"{name}.npy", mmap_mode="r") for name in ("x", "y", "counts"))
    copies, epochs, highest = (MORE_COPIES, MORE_EPOCHS, MORE_RATE) if further else (COPIES, EPOCHS, RATE)
    mirror = mirrored(names)
    rng = np.random.default_rng(SEED + seed)
    keras.utils.set_random_seed(SEED + seed)

    class Batches(keras.utils.PyDataset):  # type: ignore[misc]
        """In each round, every example once as it is and ``copies`` times changed."""

        def __init__(self) -> None:
            super().__init__()
            self.on_epoch_end()

        def on_epoch_end(self) -> None:
            self.order = rng.permutation(len(y) * (copies + 1))

        def __len__(self) -> int:
            return len(self.order) // BATCH

        def __getitem__(self, i: int) -> tuple[Array, Array, Array]:
            picked = self.order[i * BATCH : (i + 1) * BATCH]
            at, copy = picked % len(y), picked >= len(y)
            some, labels = x[at].astype(np.float32), y[at].copy()
            if copy.any():
                some[copy], labels[copy] = changed(some[copy], labels[copy], mirror, rng)
            return some, labels, counts[at]

    batches, model = Batches(), network(len(names))
    before = weights_in(further, seed) if further else [layer.get_weights() for layer in model.layers]
    for layer, old in zip(model.layers, before, strict=True):
        layer.set_weights(old)
    rate = keras.optimizers.schedules.CosineDecay(highest, len(batches) * epochs)
    model.compile(optimizer=keras.optimizers.Adam(rate), loss="sparse_categorical_crossentropy")
    fitted = model.fit(batches, epochs=epochs, shuffle=False, verbose=0)
    for layer, old in zip(model.layers, before if further else [], strict=bool(further)):
        layer.set_weights([KEPT * a + (1 - KEPT) * b for a, b in zip(old, layer.get_weights(), strict=True)])
    path = folder / f"{seed}.keras"
    model.save(path)
    print(f"network {seed}: loss {fitted.history['loss'][-1]:.4f}, {time.time() - started:.0f} s", flush=True)
    return path


def check_inputs(strangers: Path | None) -> Array:
    """Hands for the file's check of its own answers: a hand of the strangers, or an even one, flicked in the four
    directions, nearer and nearer to the end of the window. The file is published, so nobody's recordings are in it."""
    if strangers:
        with np.load(strangers) as z:
            hands = z["motion_x"][:: max(1, len(z["motion_x"]) // 32)][:32, -1]
    else:
        hands = np.random.default_rng(SEED).normal(0, 1, (32, POSE_SIZE))
    still = np.repeat(hands.reshape(-1, 1, 21, 3).astype(np.float64), MOTION_STEPS, axis=1)
    rng, ways = np.random.default_rng(SEED), list(SWIPE_DIRECTIONS)
    ends = [ease((np.arange(MOTION_STEPS) - 30 - k // 4) / 9) for k in range(len(still))]
    x = [flicked(hand, ways[k % len(ways)], ends[k], rng) for k, hand in enumerate(still)]
    return np.stack(x).reshape(-1, MOTION_STEPS, POSE_SIZE).astype(np.float32)


def write(paths: list[Path], sample: Array, about: dict[str, Any], out: Path) -> None:
    """The file Yeddin runs (yeddin/infrastructure/gesture_model.py), with a check of its answers against Keras's.
    ``sample`` is published in it, so it must not come from anybody's recordings."""
    import keras

    models = [keras.models.load_model(p) for p in paths]
    described = []
    for layer in models[0].layers:
        kind, spec = type(layer).__name__, {"type": type(layer).__name__, "weights": len(layer.get_weights())}
        if kind in ("Dense", "Conv1D"):
            spec["activation"] = layer.activation.__name__
        if kind == "Conv1D":
            spec |= {"padding": layer.padding, "strides": layer.strides[0], "dilation_rate": layer.dilation_rate[0]}
        if kind == "MaxPooling1D":
            spec |= {"pool_size": layer.pool_size[0], "strides": layer.strides[0], "padding": layer.padding}
        described.append(spec)
    spec = {
        "format": 2,
        "members": len(models),
        "features_version": FEATURES_VERSION,
        "layers": described,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        **about,
    }
    arrays = {
        f"m{m}_layer{i}_{j}": w
        for m, model in enumerate(models)
        for i, layer in enumerate(model.layers)
        for j, w in enumerate(layer.get_weights())
    }
    answers = np.mean([m.predict(sample, verbose=0) for m in models], axis=0)
    np.savez_compressed(out, spec=json.dumps(spec), check_x=sample, check_y=answers, **arrays)

    from yeddin.infrastructure.gesture_model import GestureModel

    GestureModel.load(out)  # refuses a file whose answers aren't Keras's


def keras_on_jax(jobs: int) -> None:
    """Before Keras is imported. One processor core for each job is faster than one after the other with all cores."""
    os.environ.setdefault("KERAS_BACKEND", "jax")
    if jobs > 1:
        os.environ.setdefault("XLA_FLAGS", "--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1")
        os.environ.setdefault("OMP_NUM_THREADS", "1")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--strangers", type=Path)
    parser.add_argument("--lent", type=Path)
    parser.add_argument("--finger", type=Path)
    parser.add_argument("--further", type=Path, metavar="MODEL", help="train these networks instead of new ones")
    parser.add_argument("--out", type=Path, default=Path("yeddin_motion.npz"))
    parser.add_argument("--networks", type=int, default=10, help="their answers are averaged")
    parser.add_argument("--jobs", type=int, default=4, help="networks trained at the same time, about 1.5 GB each")
    args = parser.parse_args()
    keras_on_jax(args.jobs)
    with tempfile.TemporaryDirectory() as folder:
        sources = Sources(args.dataset, args.strangers, args.lent, args.finger, args.further)
        classes = store(sources, Path(folder))
        one = partial(train, Path(folder), classes, args.further)
        with ProcessPoolExecutor(args.jobs, multiprocessing.get_context("spawn")) as pool:
            paths = list(pool.map(one, range(args.networks)))
        again = {"strangers": STRANGERS, "finger": FINGER, "kept": KEPT}
        about = {
            "kind": "motion",
            "classes": classes,
            "input_shape": [MOTION_STEPS, POSE_SIZE],
            "motion_seconds": MOTION_SECONDS,
            "motion_steps": MOTION_STEPS,
            "dataset": sources.dataset.name,
            "training": {
                "epochs": MORE_EPOCHS if args.further else EPOCHS,
                "batch": BATCH,
                "changed_copies": MORE_COPIES if args.further else COPIES,
                "lent": LENT,
                "swings": SWINGS,
                "seed": SEED,
                **({"further": args.further.name, **again} if args.further else {}),
            },
        }
        write(paths, check_inputs(sources.strangers), about, args.out)
    print(f"{args.out}: {args.networks} networks, same answers as Keras")
    return 0


if __name__ == "__main__":
    sys.exit(main())
