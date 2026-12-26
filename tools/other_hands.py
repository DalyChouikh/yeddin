"""Recorded swipes, done by the hands of people who never recorded any.

    python tools/other_hands.py FOLDER                          # does Yeddin see them? (needs the test recordings)
    python tools/other_hands.py FOLDER --train DATASET --out OUT.npz    # examples to train on

All recorded swipes are of two people. A model that also learns from strangers, but only what isn't a swipe, learns to
tell strangers from those two, and then ignores a stranger's swipes (docs/DIFFICULTIES.md, 2026-12-25). So here the
movement of a recorded hand, with the bending of its fingers, is given to a stranger's hand, which keeps its own shape
and its own tracker noise. For training it is done with swipes and with everything else alike, and those hands also
make flicks drawn from a formula (tools/drawn_flicks.py).

FOLDER is that of tools/strangers.py. The people who lend their hands for the test are its 20 test people, who lend
none for the training. DATASET is what tools/build_dataset.py writes.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import strangers
from build_dataset import (
    BACK_UP,
    BEFORE,
    MOTION_CLASSES,
    RUN_UP,
    WINDING,
    WOUND,
    Samples,
    ending,
    motion_samples,
)
from drawn_flicks import drawn
from evaluate_models import load_tests

from yeddin.application.gesture_recognition import KNUCKLES, NONE
from yeddin.application.swipes import CERTAIN, LIKELY
from yeddin.core.paths import data_dir
from yeddin.domain.features import MOTION_SECONDS, MOTION_STEPS, POSE_SIZE, motion_window
from yeddin.domain.hand import Handedness, Landmark
from yeddin.infrastructure.bundled_models import MOTION_MODEL, load_bundled
from yeddin.infrastructure.gesture_model import GestureModel
from yeddin.infrastructure.recordings import LabelKind, Recording

Array = npt.NDArray[Any]
COPIES = 3  # of each swipe, by three hands
DRAWN = 17000  # examples drawn from a formula, six in ten of them flicks (tools/drawn_flicks.py)
MOVING, RESTING = 9000, 3000  # examples of "none" that move about as far as a swipe, and that hardly do
CHANGED = 0.5  # share of the examples that move further or less far, faster or slower, than recorded
SMALLER, LARGER, SLOWER, FASTER = 0.7, 1.5, 0.7, 1.4
_FAR = 0.5  # palm lengths within the last _LAST steps
_LAST = 20
_EVERY, _SMOOTH = 5, 9  # frames between two windows of a lent hand; steps over which its own movement is taken out
_ROAMS = 1.5  # palm lengths: a hand that moves more than this isn't lent
_START = 12  # steps over which the lent hand's shape is measured
SHAPE = (MOTION_STEPS, 21, 3)


# ----------------------------------------------------------------------------------------------------- lending
def _fit(a: Array, b: Array) -> tuple[Array, Array, Array, Array]:
    """For each of n hands (n, 21, 3): the size, turn and shift that bring ``a`` nearest to ``b`` (Umeyama, 1991)."""
    middle_a, middle_b = a.mean(axis=1, keepdims=True), b.mean(axis=1, keepdims=True)
    u, d, v = np.linalg.svd(np.einsum("nki,nkj->nij", b - middle_b, a - middle_a))
    sign = np.ones_like(d)
    sign[:, 2] = np.sign(np.linalg.det(u @ v))
    size = (d * sign).sum(axis=1) / ((a - middle_a) ** 2).sum(axis=(1, 2))
    return size, (u * sign[:, None]) @ v, middle_a, middle_b


def _moved(fit: tuple[Array, Array, Array, Array], points: Array) -> Array:
    size, turn, before, after = fit
    return np.asarray(size[:, None, None] * np.einsum("nij,nkj->nki", turn, points - before) + after)


def lend(movement: Array, hand: Array) -> Array:
    """The movement of one window done by the hand of another; all three are (steps, 21, 3) in palm lengths."""
    movement, hand = movement.astype(np.float64), hand.astype(np.float64)
    start = np.repeat(movement[:1], len(movement), axis=0)
    shape = np.repeat(np.median(hand[:_START], axis=0)[None], len(hand), axis=0)
    path = _fit(start, movement)
    bending = movement - _moved(path, start)
    lent = _moved(path, _moved(_fit(shape, start), hand)) + bending
    return np.asarray(lent - lent[:, Landmark.WRIST].mean(axis=0), np.float32)


def at_speed(window: Array, speed: float) -> Array:
    """The same movement, ending at the same time, ``speed`` times as fast."""
    at = np.clip(MOTION_STEPS - 1 - (MOTION_STEPS - 1 - np.arange(MOTION_STEPS)) * speed, 0, MOTION_STEPS - 1)
    low = np.floor(at).astype(int)
    part = (at - low)[:, None, None]
    return np.asarray(window[low] * (1 - part) + window[np.minimum(low + 1, MOTION_STEPS - 1)] * part)


def at_size(window: Array, size: float) -> Array:
    """The same hand moving ``size`` times as far."""
    middle = window.mean(axis=1, keepdims=True)
    return np.asarray(window - middle + middle[:1] + (middle - middle[:1]) * size)


# ------------------------------------------------------------------------------------------------------- hands
def still_hands(video: strangers.Video) -> list[Array]:
    """Windows in which this person points, with the slow movement of the hand taken out. Left hands are mirrored:
    the recorded ones are right hands."""
    points, t_ms = video.points.copy(), video.t_ms
    if video.side is Handedness.LEFT:
        points[..., 0] = 1 - points[..., 0]
    length = int(np.ceil(MOTION_SECONDS * strangers.FPS)) + 4
    found = []
    for k in range(length, len(points), _EVERY):
        part = slice(k - length, k + 1)
        if (video.doing[part] != strangers.POINTING).any():
            continue
        window = motion_window(t_ms[part], points[part], float(t_ms[k]), strangers.ASPECT, mirrored=False)
        if window is None:
            continue
        hand = window.reshape(SHAPE).astype(np.float64)
        palm = hand[:, [Landmark.WRIST, *KNUCKLES]].mean(axis=1)
        if np.ptp(palm[:, :2], axis=0).max() > _ROAMS:
            continue
        padded = np.pad(palm, ((_SMOOTH // 2, _SMOOTH // 2), (0, 0)), "edge")
        slow = np.stack([np.convolve(padded[:, j], np.ones(_SMOOTH) / _SMOOTH, "valid") for j in range(3)], axis=1)
        found.append((hand - slow[:, None]).astype(np.float16))
    return found


def _still(folder: Path, name: str) -> list[Array]:
    return still_hands(strangers.load(folder, name))


# ---------------------------------------------------------------------------------------------------- training
def _examples(x: Array, y: Array, run_ups: Array, hands: Array, job: tuple[int, Array]) -> Array:
    seed, some = job
    rng, made = np.random.default_rng(1000 + seed), []
    for i in some:
        movement = x[i].reshape(SHAPE).astype(np.float64)
        if rng.random() < CHANGED:
            # only made smaller and slower when it isn't a swipe: larger or faster, it could be one. And a flick up
            # after a run-up isn't made slower: it would be the hand coming back up
            size = np.exp(rng.uniform(np.log(SMALLER), np.log(LARGER if y[i] else 1)))
            speed = np.exp(rng.uniform(0 if run_ups[i] else np.log(SLOWER), np.log(FASTER if y[i] else 1)))
            movement = at_speed(at_size(movement, size), speed)
        made.append(lend(movement, hands[rng.integers(len(hands))]).reshape(MOTION_STEPS, POSE_SIZE))
    return np.stack(made).astype(np.float16)


def chosen(x: Array, y: Array, wind_ups: Array, rng: np.random.Generator) -> Array:
    """Which examples are lent to other hands, ``y`` being 0 for "none": those of wind-ups all once, as there are
    several of each swipe already."""
    at = x.reshape(-1, *SHAPE)[:, -_LAST:, [*KNUCKLES, Landmark.INDEX_TIP], :2].mean(axis=2)
    far = np.ptp(at, axis=1).max(axis=1) > _FAR
    moving, resting = (rng.permutation(np.flatnonzero((y == 0) & ~wind_ups & which)) for which in (far, ~far))
    swipes = np.repeat(np.flatnonzero((y > 0) & ~wind_ups), COPIES)
    return np.concatenate([swipes, moving[:MOVING], resting[:RESTING], np.flatnonzero(wind_ups)])


# ------------------------------------------------------------------------------------------------------ testing
def recorded_swipes(data: Path) -> tuple[Array, list[tuple[str, slice]]]:
    """Every window of the swipes in the test recordings, and for each swipe its name and its windows."""
    windows: list[Array] = []
    swipes: list[tuple[str, slice]] = []
    for test in load_tests():
        if "motion" not in test.use:
            continue
        samples = Samples()
        motion_samples(Recording.load(data / test.file), test.file, frozenset({LabelKind.MOTION}), samples, test.skip)
        x, y, _ = samples.arrays((MOTION_STEPS, POSE_SIZE))
        edges = np.flatnonzero(np.diff(y, prepend=0, append=0))
        for first, last in pairwise(edges):
            if y[first]:
                start = len(windows)
                windows += [w.reshape(SHAPE) for w in x[first:last]]
                swipes.append((MOTION_CLASSES[y[first]], slice(start, len(windows))))
    return np.stack(windows), swipes


def seen(model: GestureModel, windows: Array, swipes: list[tuple[str, slice]]) -> Array:
    """How sure the model gets of each swipe."""
    x = windows.reshape(-1, MOTION_STEPS, POSE_SIZE).astype(np.float32)
    p = np.concatenate([model.predict(x[i : i + 256]) for i in range(0, len(x), 256)])
    return np.array([p[part, model.classes.index(name)].max() for name, part in swipes])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--train", type=Path, metavar="DATASET", help="lend its examples to the 30 training people")
    parser.add_argument("--out", type=Path, default=Path("other_hands.npz"))
    parser.add_argument("--data", type=Path, default=data_dir(), help="where the test recordings are")
    parser.add_argument("--model", type=Path, help="the swipe model to test (the one in the app)")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    people = strangers.split(strangers.videos(args.folder))
    with ProcessPoolExecutor(args.jobs) as pool:
        names = people[0 if args.train else 1]
        found = list(pool.map(partial(_still, args.folder), names))
        if args.train:
            with np.load(args.train) as z:
                x, y, groups = z["motion_x"], z["motion_y"], z["motion_group"]
                if json.loads(str(z["meta"]))["motion_classes"][0] != NONE:
                    raise ValueError(f"the first class of {args.train} isn't {NONE!r}")
            hands = np.stack([h for some in found for h in some])
            which = chosen(x, y, ending(groups, BEFORE, WOUND, WINDING, RUN_UP, BACK_UP), np.random.default_rng(1))
            jobs = list(enumerate(np.array_split(which, 16)))
            made = list(pool.map(partial(_examples, x, y, ending(groups, RUN_UP), hands), jobs))
            flicks = list(pool.map(partial(drawn, hands, DRAWN // 16), range(16)))
            np.savez_compressed(
                args.out,
                motion_x=np.concatenate([*made, *(f[0] for f in flicks)]),
                motion_y=np.concatenate([y[which], *(f[1] for f in flicks)]),
                motion_group=np.concatenate([groups[which], *(f[2] for f in flicks)]),
            )
            print(f"{int((y[which] > 0).sum())} examples of swipes, {int((y[which] == 0).sum())} of {NONE!r}", end="")
            print(f" and {DRAWN} drawn ones, by")
            lenders = {strangers.person(n) for n, some in zip(names, found, strict=True) if some}
            print(f"{len(hands)} hands of {len(lenders)} people: {args.out}")
            return 0
    model = GestureModel.load(args.model) if args.model else load_bundled(MOTION_MODEL)
    windows, swipes = recorded_swipes(args.data)
    by_person: dict[str, list[Array]] = {}
    for name, some in zip(names, found, strict=True):
        by_person.setdefault(strangers.person(name), []).extend(some)
    able = [hands for hands in by_person.values() if hands]
    rng = np.random.default_rng(0)
    each = [able[k % len(able)] for k in range(len(swipes))]
    hand_of = [hands[rng.integers(len(hands))] for hands in each]

    def lent(change: Any) -> Array:
        return np.stack(
            [lend(change(w), h) for (_, part), h in zip(swipes, hand_of, strict=True) for w in windows[part]]
        )

    print(f"{len(swipes)} recorded swipes, by the hands of {len(able)} people the model never saw")
    print(f"{'the model is sure to':32}{LIKELY:.0%}{CERTAIN:8.0%}")
    for title, those in (
        ("as recorded", windows),
        ("by their hands", lent(lambda w: w)),
        ("and slower", lent(lambda w: at_speed(w, SLOWER))),
        ("and faster", lent(lambda w: at_speed(w, FASTER))),
        ("and smaller", lent(lambda w: at_size(w, SMALLER))),
    ):
        sure = seen(model, those, swipes)
        print(f"  {title:28}{np.mean(sure >= LIKELY):6.1%}{np.mean(sure >= CERTAIN):8.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
