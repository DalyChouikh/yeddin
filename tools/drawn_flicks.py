"""Flicks drawn from a formula and done by a real hand, to train the swipe model (used by tools/other_hands.py).

The recorded swipes are of two people, and each flicks in a way of their own: mostly with the wrist, in a few tenths of
a second. A model that knows only those sees 0 to 86% of the flicks someone else might make, with the whole arm for
instance (docs/DIFFICULTIES.md, 2026-12-26). Here the hand moves by the arm, turns at the wrist, or both, in a way
drawn anew each time. What isn't a swipe is drawn the same way: the hand swinging back before a flick, coming back
after one, or moving as far but slowly. So being drawn says nothing about the answer.

A flick up is also drawn with a run-up: the finger rests pointing up, goes all the way down, and flicks up from there.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt
from build_dataset import (
    MOTION_CLASSES,
    NONE,
    NOT_QUICK,
    QUICK,
    RUN_UP,
    SWIPE_DIRECTIONS,
    WINDING,
    ease,
    followed,
)

from yeddin.application.swipes import pace, quickness
from yeddin.domain.features import MOTION_SECONDS, MOTION_STEPS
from yeddin.domain.hand import Landmark

Array = npt.NDArray[Any]
FLICK, BACK, SLOW = "flick", "back", "slow"
_KINDS = {FLICK: 0.5, WINDING: 0.125, BACK: 0.16, SLOW: 0.085, RUN_UP: 0.13}
#: Lowest and highest. How far the fingertip goes, in palm lengths, is that of 90% of the recorded swipes: a shorter
#: move is just the cursor going somewhere. Times are in steps of the window (34 ms).
_SIDEWAYS, _UP_OR_DOWN = (1.2, 3.3), (1.1, 2.2)
_STEPS, _SLOW_STEPS, _LEAD_STEPS, _BACK_STEPS = (5, 14), (26, 46), (4, 13), (5, 16)
_SWING = (0.15, 0.7)  # share of the flick; longer, the swing looks like a flick itself
#: A run-up: down, a stay there, up. After a down swipe, the hand comes back up more slowly than after the others, or
#: it would be such a flick; ``quickness`` is what tells them apart.
_DOWN_STEPS, _STAY_STEPS, _UP_STEPS, _BACK_UP_STEPS = (6, 20), (0, 16), (4, 10), (10, 30)
_MOST = np.radians(80)  # that a wrist bends to one side


def turned(hand: Array, angle: Array, axis: int) -> Array:
    """(steps, 21, 3) points turned about the wrist by ``angle`` (steps) around ``axis``: 0 is x, 2 is z."""
    c, s = np.cos(angle)[:, None], np.sin(angle)[:, None]
    wrist = hand[:, [Landmark.WRIST]]
    away = hand - wrist
    a, b = (0, 1) if axis == 2 else (1, 2)
    out = away.copy()
    out[..., a] = c * away[..., a] - s * away[..., b]
    out[..., b] = s * away[..., a] + c * away[..., b]
    return np.asarray(out + wrist)


def progress(kind: str, label: str, rng: np.random.Generator) -> Array:
    """How much of the flick is done at each step of the window: 0 before, 1 after, below 0 while swinging back."""
    last, step = MOTION_STEPS - 1, np.arange(MOTION_STEPS)
    steps, lead = rng.uniform(*(_SLOW_STEPS if kind == SLOW else _STEPS)), rng.uniform(*_LEAD_STEPS)
    swing = rng.uniform(*_SWING) if kind == WINDING or rng.random() < 0.5 else 0.0
    ends = (
        last
        + {
            FLICK: rng.uniform(-8, 1),
            WINDING: rng.uniform(0.8 * steps, steps + 0.7 * lead),
            BACK: -rng.uniform(5, 26),
            SLOW: rng.uniform(-6, 0.5 * steps),
        }[kind]
    )
    begins = ends - steps
    done = ease((step - begins) / steps) * (1 + swing) - ease((step - begins + lead) / lead) * swing
    if kind == BACK:
        back = rng.uniform(*(_BACK_UP_STEPS if label == "swipe_down" else _BACK_STEPS))
        turns_at = min(ends + rng.uniform(0, 7), last - 0.55 * back)
        done -= ease((step - turns_at) / back) * rng.uniform(0.75, 1.15)
    return np.asarray(done)


def run_up(rng: np.random.Generator) -> Array:
    """The same for a flick up with a run-up: 1 while the finger points up, 0 when it is down."""
    step = np.arange(MOTION_STEPS)
    down, stay, up = (rng.uniform(*s) for s in (_DOWN_STEPS, _STAY_STEPS, _UP_STEPS))
    stay *= rng.random() < 2 / 3
    leaves = MOTION_STEPS - 1 + rng.uniform(-9, 0.4 * up) - up
    creep = rng.uniform(0, 0.3) * (stay > 4 and rng.random() < 0.5)
    risen = creep * np.clip((step - leaves + stay) / max(stay, 1), 0, 1) + (1 - creep) * ease((step - leaves) / up)
    return np.asarray(1 - ease((step - leaves + stay + down) / down) + risen)


def up_again(window: Array) -> float:
    """How much the way up of a hand that went down looks like a flick: the ``quickness`` of (steps, 21, 3) points."""
    t_ms, down = np.linspace(0, MOTION_SECONDS * 1000, MOTION_STEPS), followed(window)
    low = int(np.argmax(down))
    if low in (0, MOTION_STEPS - 1):
        return 0.0
    return quickness(pace(t_ms[low:], -down[low:]), pace(t_ms[: low + 1], down[: low + 1]))


def flicked(hand: Array, label: str, done: Array, rng: np.random.Generator) -> Array:
    """The hand (steps, 21, 3), in palm lengths, flicked in the direction of ``label`` as far as ``done`` says."""
    along = SWIPE_DIRECTIONS[label].astype(float)
    reach = np.exp(rng.uniform(*np.log(_SIDEWAYS if along[0] else _UP_OR_DOWN)))
    arm = rng.choice([0.0, 1.0, rng.uniform(0.2, 0.8)], p=[0.2, 0.2, 0.6])  # its share; the rest is the wrist's
    length = float(np.median(np.linalg.norm(hand[:, Landmark.INDEX_TIP] - hand[:, Landmark.WRIST], axis=1)))
    if along[0]:
        angle = 2 * np.arcsin(min((1 - arm) * reach / (2 * length), np.sin(_MOST / 2)))
        by_wrist = 2 * length * np.sin(angle / 2)
        moved = turned(hand, along[0] * angle * (done - rng.uniform(0.3, 0.7)), axis=2)
    else:  # upright, the fingers point up; leaning forward, at the camera
        angle = np.arccos(max(1 - (1 - arm) * reach / length, np.cos(_MOST)))
        by_wrist = length * (1 - np.cos(angle))
        moved = turned(hand, angle * (1 - done if along[1] < 0 else done), axis=0)
    drift = rng.normal(0, 0.2) * along[::-1]
    moved[..., :2] += done[:, None, None] * (reach - by_wrist) * (along + drift)
    return np.asarray(moved - moved[:, Landmark.WRIST].mean(axis=0))


def drawn(hands: Array, count: int, seed: int) -> tuple[Array, Array, Array]:
    """``count`` windows of ``hands`` (n, steps, 21, 3) that flick, or do something close to it; their classes, and
    their groups."""
    rng = np.random.default_rng(seed)
    x, y, groups = [], [], []
    for _ in range(count):
        kind = str(rng.choice(list(_KINDS), p=list(_KINDS.values())))
        label = "swipe_up" if kind == RUN_UP else str(rng.choice(list(SWIPE_DIRECTIONS)))
        while True:  # with another hand each time: some jump about too much for either
            hand = hands[rng.integers(len(hands))].astype(np.float64)
            done = run_up(rng) if kind == RUN_UP else progress(kind, label, rng)
            window = flicked(hand, label, done, rng)
            if kind == RUN_UP and up_again(window) < QUICK:
                continue
            if kind == BACK and label == "swipe_down" and up_again(window) > NOT_QUICK:
                continue
            break
        x.append(window.reshape(MOTION_STEPS, -1).astype(np.float16))
        y.append(MOTION_CLASSES.index(label if kind in (FLICK, RUN_UP) else NONE))
        groups.append(f"drawn/{label}/{kind}")
    return np.stack(x), np.array(y), np.array(groups)
