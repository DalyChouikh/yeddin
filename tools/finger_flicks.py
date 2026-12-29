"""Flicks of the index finger, drawn from a formula and done by real hands, to train the swipe model.

    python tools/finger_flicks.py FOLDER --out finger.npz       # FOLDER as for tools/strangers.py

The recorded swipes, and those of tools/drawn_flicks.py, are made with the wrist and the arm: the palm goes at least a
quarter of the way along. Most people who were only asked to flick kept the hand still and moved the finger, and the
model saw next to nothing of it (docs/DIFFICULTIES.md, 2026-12-29). Here the finger turns at its knuckle, alone or with
a little of the wrist and the arm, once or several times in a row, seen from the front or from the side. One in seven
is a wave of the whole arm. What isn't a swipe is drawn the same way: the hand coming back, resting before the next
flick, or moving slowly. The hands are those of the 30 training people, held still; nobody's flicks are in it.
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import strangers
from build_dataset import MOTION_CLASSES, NONE, SWIPE_DIRECTIONS, ease
from drawn_flicks import BACK, FLICK, SLOW
from other_hands import still_hands

from yeddin.domain.features import MOTION_STEPS
from yeddin.domain.hand import Landmark

Array = npt.NDArray[Any]
BEFORE = "before"  # the next flick hasn't begun
_KINDS = {FLICK: 0.6, BACK: 0.2, SLOW: 0.08, BEFORE: 0.12}
EXAMPLES = 34000
_WAVES = 0.15  # share made with the whole arm
_FROM_THE_SIDE = 0.5  # share of the flicks up and down seen by a camera beside the hand, up to 75 degrees
#: How far the fingertip goes, in palm lengths, to the side and up or down.
_REACH, _REACH_UP, _WAVE, _WAVE_UP = (0.9, 2.4), (0.8, 2.1), (1.8, 5.5), (1.8, 3.5)
_FLICK_STEPS, _SLOW_STEPS = (3, 14), (24, 46)  # steps of the window, 34 ms each
_TOO_FAST_BACK = 1.35  # a way back that isn't this much longer than the flick could be the flick itself: left out


def _between(rng: np.random.Generator, ends: tuple[float, float]) -> float:
    """Small ones as often as large ones, in proportion."""
    return float(np.exp(rng.uniform(*np.log(ends))))


def _turned(points: Array, pivot: Array, angle: Array, axis: int) -> Array:
    """(steps, n, 3) points turned about ``pivot`` (steps, 3) by ``angle`` (steps) around ``axis``: 0 is x, 2 is z."""
    c, s = np.cos(angle)[:, None], np.sin(angle)[:, None]
    away = points - pivot[:, None]
    a, b = (0, 1) if axis == 2 else (1, 2)
    out = away.copy()
    out[..., a] = c * away[..., a] - s * away[..., b]
    out[..., b] = s * away[..., a] + c * away[..., b]
    return np.asarray(out + pivot[:, None])


def _rolled(hand: Array, angle: Array) -> Array:
    """The hand turned about the line from the wrist to the index knuckle, as the forearm does in a wave."""
    axis = hand[:, Landmark.INDEX_MCP] - hand[:, Landmark.WRIST]
    axis = (axis / np.linalg.norm(axis, axis=1, keepdims=True))[:, None]
    away = hand - hand[:, [Landmark.WRIST]]
    c, s = np.cos(angle)[:, None, None], np.sin(angle)[:, None, None]
    along = axis * (away * axis).sum(-1, keepdims=True)
    return np.asarray(away * c + np.cross(axis, away) * s + along * (1 - c) + hand[:, [Landmark.WRIST]])


def progress(kind: str, rng: np.random.Generator) -> tuple[Array, float, float]:
    """How much of the flick is done at each step, 0 before and 1 after, and the steps of a flick and of a way back.
    In a row, the flicks before it are in the window too."""
    last, step = MOTION_STEPS - 1, np.arange(MOTION_STEPS, dtype=float)
    flick = _between(rng, _FLICK_STEPS)
    back = float(np.clip(flick * np.exp(rng.normal(0.35, 0.3)), 3, 30))
    row, swings_first = rng.random() < 0.6, rng.random() < 0.5
    far = rng.uniform(4, 30) if swings_first else rng.uniform(1, 18)  # steps the hand stays there
    home = rng.uniform(1, 12) if swings_first else rng.uniform(4, 40)
    if kind == FLICK:
        end = last + rng.uniform(-6, 1)
    elif kind == BACK:
        end = last - rng.uniform(0.6, 1) * back - far
    elif kind == SLOW:
        flick, row = rng.uniform(*_SLOW_STEPS), False
        end = last + rng.uniform(-6, 0.5 * flick)
    else:
        end = last + flick + rng.uniform(1, 20)
    done = ease((step - end + flick) / flick) - ease((step - end - far) / back) * rng.uniform(0.85, 1.1)
    if row or kind == BEFORE:
        for _ in range(3):
            end -= flick + home  # home again
            size = rng.uniform(0.8, 1.15)
            done += size * (1 - ease((step - end + back) / back))
            end -= back + far
            done -= size * (1 - ease((step - end + flick) / flick))
    return np.asarray(done), flick, back


def by_finger(hand: Array, label: str, done: Array, rng: np.random.Generator) -> Array:
    """The hand (steps, 21, 3), in palm lengths, whose index finger flicks in the direction of ``label``."""
    along = SWIPE_DIRECTIONS[label].astype(float)
    finger = 1.0 if rng.random() < 0.35 else rng.uniform(0.3, 0.95)  # its share of the way
    arm = (1 - finger) * rng.uniform(0, 0.5)
    wrist = 1 - finger - arm
    from_knuckle = np.median(np.linalg.norm(hand[:, Landmark.INDEX_TIP] - hand[:, Landmark.INDEX_MCP], axis=1))
    from_wrist = np.median(np.linalg.norm(hand[:, Landmark.INDEX_TIP] - hand[:, Landmark.WRIST], axis=1))
    rest = slice(Landmark.INDEX_PIP, Landmark.INDEX_TIP + 1)
    knuckle, moved = hand[:, Landmark.INDEX_MCP], hand.copy()
    if along[0]:
        reach = _between(rng, _REACH)
        at = along[0] * (done - rng.uniform(0.25, 0.75))
        moved[:, rest] = _turned(
            hand[:, rest], knuckle, 2 * np.arcsin(min(finger * reach / 2 / from_knuckle, 0.8)) * at, 2
        )
        moved = _turned(
            moved, moved[:, Landmark.WRIST], 2 * np.arcsin(min(wrist * reach / 2 / from_wrist, 0.6)) * at, 2
        )
    else:  # upright, the finger points up; bent, at the camera and down
        reach, curl, upright = _between(rng, _REACH_UP), rng.uniform(0, 0.6), np.radians(rng.uniform(-10, 15))
        bent = np.arccos(np.clip(np.cos(upright) - min(finger * reach / from_knuckle, 1.85), -0.9, 1)) - upright
        at = done if along[1] > 0 else 1 - done
        angle = upright + bent / (1 + curl / 2) * at
        moved[:, rest] = _turned(hand[:, rest], knuckle, angle, 0)
        tip = slice(Landmark.INDEX_DIP, Landmark.INDEX_TIP + 1)
        moved[:, tip] = _turned(moved[:, tip], moved[:, Landmark.INDEX_PIP], angle * curl, 0)
        moved = _turned(moved, moved[:, Landmark.WRIST], np.arccos(max(1 - wrist * reach / from_wrist, 0.2)) * at, 0)
        if rng.random() < _FROM_THE_SIDE:  # the finger folds across the picture
            beside, deep = np.radians(rng.uniform(-75, 75)), moved[..., 2] - hand[..., 2]
            moved[..., 0] += np.sin(beside) * deep
            moved[..., 2] = hand[..., 2] + np.cos(beside) * deep
    moved[..., 2] = hand[..., 2] + (moved[..., 2] - hand[..., 2]) * rng.uniform(0.3, 1.1)  # what the tracker sees of it
    moved[..., :2] += done[:, None, None] * arm * reach * (along + rng.normal(0, 0.15) * along[::-1])
    return np.asarray(moved)


def by_arm(hand: Array, label: str, done: Array, rng: np.random.Generator) -> Array:
    """The hand waved by the whole arm."""
    along = SWIPE_DIRECTIONS[label].astype(float)
    reach = _between(rng, _WAVE if along[0] else _WAVE_UP)
    turn = np.radians(rng.uniform(0, 125 if along[0] else 60))
    at = done - rng.uniform(0.25, 0.75)
    if along[0]:
        moved = _turned(hand, hand[:, Landmark.WRIST], along[0] * turn * at, 2)
        if rng.random() < 0.5:
            moved = _rolled(moved, np.radians(rng.uniform(-80, 80)) * at)
    else:
        moved = _turned(hand, hand[:, Landmark.WRIST], turn * (done if along[1] > 0 else 1 - done), 0)
    by_turning = 3.2 * np.sin(turn / 2) if rng.random() < 0.7 else 0.0
    moved[..., :2] += done[:, None, None] * max(reach - by_turning, 0.6) * (along + rng.normal(0, 0.12) * along[::-1])
    return moved


def drawn(hands: Array, count: int, seed: int) -> tuple[Array, Array, Array]:
    """``count`` windows of ``hands`` (n, steps, 21, 3) that flick, or do something close to it; their classes, and
    their groups."""
    rng = np.random.default_rng(seed)
    x, y, groups = [], [], []
    while len(x) < count:
        kind, label = str(rng.choice(list(_KINDS), p=list(_KINDS.values()))), str(rng.choice(list(SWIPE_DIRECTIONS)))
        done, flick, back = progress(kind, rng)
        if kind == BACK and back < _TOO_FAST_BACK * flick:
            continue
        hand = hands[rng.integers(len(hands))].astype(np.float64)
        moved = (by_arm if rng.random() < _WAVES else by_finger)(hand, label, done, rng)
        moved += rng.normal(0, 0.008, moved.shape)
        moved -= moved[:, Landmark.WRIST].mean(axis=0)
        x.append(moved.reshape(MOTION_STEPS, -1).astype(np.float16))
        y.append(MOTION_CLASSES.index(label if kind == FLICK else NONE))
        groups.append(f"finger/{label}/{kind}")
    return np.stack(x), np.array(y), np.array(groups)


def _still(folder: Path, name: str) -> list[Array]:
    return still_hands(strangers.load(folder, name))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, default=Path("finger.npz"))
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    people, _ = strangers.split(strangers.videos(args.folder))
    with ProcessPoolExecutor(args.jobs) as pool:
        hands = np.stack([h for some in pool.map(partial(_still, args.folder), people) for h in some])
        parts = list(pool.map(partial(drawn, hands, EXAMPLES // 16), range(16)))
    x, y, groups = (np.concatenate(p) for p in zip(*parts, strict=True))
    np.savez_compressed(args.out, motion_x=x, motion_y=y, motion_group=groups)
    print(f"{len(y)} examples, {int((y > 0).sum())} of them flicks, by {len(hands)} hands: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
