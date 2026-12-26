"""Builds the training dataset from the recordings listed in dataset/recordings.toml.

    python tools/build_dataset.py                    # -> %LOCALAPPDATA%/Yeddin/datasets/yeddin-<stamp>.npz
    python tools/build_dataset.py --out dataset.npz

Only the listed recordings are used, and from each only the listed kinds of segment, so a flawed session can't slip
in. The inputs are computed by yeddin.domain.features, the same code live inference uses. The output is one .npz
for the training notebook; its layout is in docs/DATASET.md.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import re
import sys
import time
import tomllib
import zlib
from collections import Counter
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

import numpy as np
import numpy.typing as npt
from record_gestures import POSE_LABELS, ROW_SUFFIX, SWIPES

from yeddin import __version__
from yeddin.application.gesture_recognition import KNUCKLES
from yeddin.application.swipes import pace, quickness
from yeddin.core.paths import data_dir
from yeddin.domain.features import (
    FEATURES_VERSION,
    MOTION_SECONDS,
    MOTION_STEPS,
    POSE_SIZE,
    motion_window,
    pose_vector,
)
from yeddin.domain.hand import FloatArray, Handedness, Landmark
from yeddin.infrastructure.model_store import sha256_of
from yeddin.infrastructure.recordings import DISCARDED, NO_SEGMENT, LabelKind, Recording

MANIFEST = Path(__file__).resolve().parents[1] / "dataset" / "recordings.toml"
FORMAT = 1

NONE = "none"  # the motion model's "no swipe" class
POSE_CLASSES = POSE_LABELS
MOTION_CLASSES = (NONE, *(label for label, _, _ in SWIPES))
SWIPE_DIRECTIONS = {label: np.array(direction) for label, _, direction in SWIPES}  # as the user sees it

NONE_STRIDE_MS = 100  # between two 'none' windows
#: A swipe must move the hand's centre (``_SWIPE_POINTS``) at least this far (fraction of the image).
MIN_SWIPE_TRAVEL = 0.08
#: The return movement has started once the hand is back under this fraction of the swipe's distance.
RETURN_FRACTION = 0.9
#: Windows ending this long after the return started are 'none' examples: the hand coming back is not a swipe.
#: Measured on unseen data, the first model (trained without them) read 27 returns and moves between steps as swipes.
RETURN_NONE_AFTER_MS = 200
#: The four knuckles and four fingertips. The knuckles alone missed wrist flicks, where the fingertips move and the
#: knuckles hardly do: 4 of P2's 9 down swipes in a row (knuckles 0.04-0.08, fingertips 0.18-0.20) and 6 single
#: swipes over all sessions, P1's too. Every other swipe count stayed the same.
_SWIPE_POINTS = [5, 9, 13, 17, 8, 12, 16, 20]
#: Copies of each cued swipe with the hand swinging back first, and windows taken from each. A swing longer than this
#: share of the swipe can't be told from one until the hand turns round, so it is never an example of 'none'.
WIND_UPS, _WIND_UP_WINDOWS = 2, 8
_LOOKS_LIKE_A_SWIPE = 0.7
BEFORE, WOUND, WINDING = "before", "wound", "winding"  # how their groups end: before the swing, after it, during it
#: A finger that rests pointing up must first go down for a flick up. RUN_UPS of each cued down swipe are played again
#: that way, slowly down and fast up, and BACKS as they are, fast down and slowly up (``run_up_samples``).
RUN_UPS, BACKS = 6, 4
RUN_UP, BACK_UP = "run_up", "back_up"  # how their groups end
_RUN_UP_WINDOWS = 4
#: What tells them apart is the pace of the way up, weighed with that of the way down (``quickness``). Of 167 recorded
#: down swipes, 95% came back up with less than 5.4; of 32 flicks up with a run-up, 94% went up with more than 5.6.
QUICK, NOT_QUICK = 6.0, 5.0
_DOWN_PACE, _UP_PACE, _BACK_PACE = (2.5, 10.0), (6.0, 12.0), (1.8, 5.5)  # palm lengths per second
_STAYS_MS = (0.0, 550.0)  # how long the hand stays down


@dataclass(frozen=True, slots=True)
class Source:
    file: str
    use: frozenset[LabelKind]
    note: str = ""
    skip: frozenset[str] = frozenset()  # segment name patterns left out, e.g. held under an older definition


def is_skipped(name: str, skip: frozenset[str]) -> bool:
    """Whether segment ``name`` matches one of the manifest's ``skip`` patterns (shell-style, e.g. 'swipe_*/idle*')."""
    return any(fnmatchcase(name, pattern) for pattern in skip)


def load_manifest(path: Path = MANIFEST) -> list[Source]:
    entries = tomllib.loads(path.read_text(encoding="utf-8")).get("recording", [])
    sources = [
        Source(e["file"], frozenset(LabelKind(u) for u in e["use"]), e.get("note", ""), frozenset(e.get("skip", ())))
        for e in entries
    ]
    if not sources:
        raise ValueError(f"{path} lists no recording")
    return sources


@dataclass
class Samples:
    """Inputs, class indices, and a group per sample: '<participant>/<session>/<segment>', for splits that keep a
    segment's strongly correlated frames on the same side, or hold out a whole session or person."""

    x: list[FloatArray] = field(default_factory=list)
    y: list[int] = field(default_factory=list)
    group: list[str] = field(default_factory=list)

    def add(self, x: FloatArray, y: int, group: str) -> None:
        self.x.append(x)
        self.y.append(y)
        self.group.append(group)

    def arrays(self, shape: tuple[int, ...]) -> tuple[FloatArray, npt.NDArray[np.int16], npt.NDArray[np.str_]]:
        x = np.stack(self.x) if self.x else np.empty((0, *shape), np.float32)
        return x.astype(np.float32), np.asarray(self.y, np.int16), np.asarray(self.group, dtype=np.str_)


@dataclass
class MotionStats:
    dropped: list[str] = field(default_factory=list)  # swipe segments that gave no window, with the reason
    returns: int = 0  # 'none' windows holding the hand coming back after a swipe
    pauses: int = 0  # 'none' windows from the pauses between steps
    row_tails: int = 0  # pauses right after a row, not used (the hand may still be swiping)
    row_swipes: int = 0  # swipes found in the rows of swipes


def named(file: str) -> dict[str, str]:
    """The participant and the time in a recording's file name: packed recordings (tools/pack_recordings.py) don't hold
    them."""
    found = re.search(r"rec-(P\d+)-.*?(\d{8}-\d{6})", file)
    return {"participant": found[1], "created": found[2]} if found else {}


def session_prefix(rec: Recording) -> str:
    """'<participant>/<session>', the session being when it was recorded (e.g. 'P1/20261205-205823')."""
    created = str(rec.meta.get("created", "unknown")).replace("-", "").replace(":", "").replace("T", "-")
    return f"{rec.meta['participant']}/{created}"


#: The pose held before each swipe, in recordings whose swipes were made pointing (their metadata says so).
SWIPE_POSE = "point"


def held_before_swipe(rec: Recording, segment: int) -> bool:
    """Is ``segment`` the "hold still" before a swipe, in a recording of pointing swipes? The swipe gate reads the
    hand there."""
    return rec.segments[segment].label == "idle" and rec.meta.get("swipe_hand") == "point"


def pose_label(rec: Recording, segment: int) -> str | None:
    """The pose the frames of ``segment`` show, or None: a pose segment's label, and in a recording of pointing
    swipes, ``SWIPE_POSE`` for the "hold still" before each swipe. The pose model, trained on poses held with the
    index straight up, named it point in 17% of a session where it pointed sideways and loosely (docs/DIFFICULTIES.md,
    2026-12-07). The sessions trained on were measured to hold a point there (the middle finger folded, median reach
    0.77 and 0.84 palm lengths); a hold that drifted into a pinch (round 10's test, 1.30) would teach the wrong pose."""
    seg = rec.segments[segment]
    if seg.kind is LabelKind.POSE:
        return seg.label
    if held_before_swipe(rec, segment):
        return SWIPE_POSE
    return None


def pose_samples(rec: Recording, prefix: str, out: Samples, skip: frozenset[str] = frozenset()) -> None:
    """Every frame with a hand, in every segment not in ``skip`` that shows a pose (``pose_label``)."""
    found = rec.found()
    for i, seg in enumerate(rec.segments):
        label = pose_label(rec, i)
        if label is None or is_skipped(seg.name, skip):
            continue
        for k in np.flatnonzero((rec.segment == i) & found):
            hand = Handedness(str(rec.handedness[k]))
            x = pose_vector(rec.image[k], rec.aspect, hand, mirrored=rec.mirrored)
            out.add(x, POSE_CLASSES.index(label), f"{prefix}/{seg.name}")


def swipe_extent(rec: Recording, segment: int) -> tuple[float, float, float] | None:
    """(onset, done, back) times in ms of the swipe in ``segment``: when the hand passed 10% and 90% of its distance
    along the asked direction, and the last frame before it came back under ``RETURN_FRACTION`` of that distance.
    None if it moved too little."""
    idx = np.flatnonzero((rec.segment == segment) & rec.found())
    if len(idx) < 2:
        return None
    centre = rec.image[idx][:, _SWIPE_POINTS, :2].mean(axis=1)
    if not rec.mirrored:
        centre[:, 0] *= -1  # as the user sees it
    travel = (centre - centre[0]) @ SWIPE_DIRECTIONS[rec.segments[segment].label]
    peak = int(np.argmax(travel))
    if travel[peak] < MIN_SWIPE_TRAVEL:
        return None
    t = rec.t_ms[idx].astype(float)
    onset = t[np.argmax(travel > 0.1 * travel[peak])]
    done = t[np.argmax(travel > 0.9 * travel[peak])]
    back = travel[peak:] < RETURN_FRACTION * travel[peak]
    last = peak + int(np.argmax(back)) - 1 if back.any() else len(t) - 1
    return onset, done, float(t[last])


def swipe_extents(rec: Recording, segment: int) -> list[tuple[float, float, float]]:
    """Every swipe in a row segment (several swipes, the hand coming back between them), as (onset, done, back) like
    ``swipe_extent``. A swipe is a rise of at least ``MIN_SWIPE_TRAVEL`` along the asked direction, ended by a fall
    of as much (hysteresis, so tracking jitter doesn't split or join swipes)."""
    idx = np.flatnonzero((rec.segment == segment) & rec.found())
    if len(idx) < 2:
        return []
    centre = rec.image[idx][:, _SWIPE_POINTS, :2].mean(axis=1)
    if not rec.mirrored:
        centre[:, 0] *= -1
    travel = centre @ SWIPE_DIRECTIONS[rec.segments[segment].label]
    t = rec.t_ms[idx].astype(float)
    rises: list[tuple[int, int]] = []
    low = high = 0
    rising = False
    for k in range(1, len(travel)):
        if not rising:
            if travel[k] < travel[low]:
                low = k
            elif travel[k] - travel[low] >= MIN_SWIPE_TRAVEL:
                rising, high = True, k
        elif travel[k] > travel[high]:
            high = k
        elif travel[high] - travel[k] >= MIN_SWIPE_TRAVEL:
            rises.append((low, high))
            rising, low = False, k
    if rising:
        rises.append((low, high))
    extents = []
    for a, b in rises:
        # the swipe starts where its speed last rose above a fifth of its peak: a slow drift before it is not part
        # of it (measured: the hand drifts towards the swipe direction during the pauses, up to 2.3 s before)
        speed = np.gradient(travel[a : b + 1], t[a : b + 1]) if b > a else np.zeros(1)
        k = int(np.argmax(speed))
        while k > 0 and speed[k - 1] > 0.2 * speed.max():
            k -= 1
        start = a + k
        size = travel[b] - travel[start]
        rise = travel[start : b + 1] - travel[start]
        onset = t[start + int(np.argmax(rise > 0.1 * size))]
        done = t[start + int(np.argmax(rise > 0.9 * size))]
        back = travel[b:] - travel[start] < RETURN_FRACTION * size
        last = b + int(np.argmax(back)) - 1 if back.any() else len(t) - 1
        extents.append((onset, done, float(t[last])))
    return extents


def in_view(rec: Recording, end_ms: float) -> bool:
    """Whether the model can see the movement ending at ``end_ms``: the window ending there has enough hand in it."""
    return motion_window(rec.t_ms, rec.image, end_ms, rec.aspect, mirrored=rec.mirrored) is not None


def _window_ends(t_ms: npt.NDArray[np.int64], first: float, last: float, stride_ms: float | None = None) -> list[float]:
    """Frame times in [first, last]: all of them, or the first one at or after every ``stride_ms`` step."""
    times = t_ms[(t_ms >= first) & (t_ms <= last)]
    if stride_ms is None or not len(times):
        return [float(t) for t in times]
    steps = np.arange(first, last + 1e-6, stride_ms)
    picked = np.searchsorted(times, steps)
    return [float(times[i]) for i in np.unique(picked[picked < len(times)])]


def _after_row(rec: Recording, first: int) -> bool:
    """Does the pause starting at frame ``first`` come right after a row of swipes?"""
    before = int(rec.segment[first - 1]) if first > 0 else NO_SEGMENT
    return before >= 0 and rec.segments[before].name.endswith(ROW_SUFFIX)


def _pause_runs(segment: npt.NDArray[np.int16]) -> list[tuple[int, int]]:
    """(first, last) frame indices of each run of pause frames."""
    pause = np.concatenate(([False], segment == NO_SEGMENT, [False]))
    edges = np.flatnonzero(np.diff(pause.astype(np.int8)))
    return [(int(a), int(b) - 1) for a, b in zip(edges[::2], edges[1::2], strict=True)]


def motion_samples(
    rec: Recording, prefix: str, use: frozenset[LabelKind], out: Samples, skip: frozenset[str] = frozenset()
) -> MotionStats:
    """Motion windows from the segments of the kinds in ``use``, except those in ``skip``:

    - swipe segments: windows holding the whole swipe and none of the return, labelled with the swipe; then
      windows from ``RETURN_NONE_AFTER_MS`` after the return started, labelled 'none';
    - every other segment (idle, no_swipe, poses, whose hands move without swiping): 'none' windows inside it;
    - when motions are used, 'none' windows inside the pauses between steps, where the hand moves back, gets
      ready or rests. Frames dropped with R (marked DISCARDED) are not pauses and are never used. The pause right
      after a row is left out: people keep swiping after the row's time is up (measured: 54 swipe-sized moves along
      the row's direction in those pauses of 7 sessions, many within 2 s and as fast as swipes), and would teach
      the model that a swipe is none.
    """
    window_ms = MOTION_SECONDS * 1000
    none = MOTION_CLASSES.index(NONE)
    stats = MotionStats()

    def add(ends: list[float], label: int, group: str) -> int:
        windows = [motion_window(rec.t_ms, rec.image, end, rec.aspect, mirrored=rec.mirrored) for end in ends]
        for window in windows:
            if window is not None:
                out.add(window, label, group)
        return sum(w is not None for w in windows)

    for i, seg in enumerate(rec.segments):
        if seg.kind not in use or is_skipped(seg.name, skip):
            continue
        group = f"{prefix}/{seg.name}"
        times = rec.t_ms[rec.segment == i]
        if seg.label not in SWIPE_DIRECTIONS:
            add(_window_ends(times, times[0] + window_ms, times[-1], NONE_STRIDE_MS) if len(times) else [], none, group)
            continue
        if seg.name.endswith(ROW_SUFFIX):
            extents = swipe_extents(rec, i)
            if not extents:
                stats.dropped.append(f"{group}: no swipe found in the row")
            for n, (onset, done, back) in enumerate(extents):
                ends = _window_ends(rec.t_ms, done, min(onset + window_ms, back))
                if add(ends, MOTION_CLASSES.index(seg.label), group):
                    stats.row_swipes += 1
                else:
                    stats.dropped.append(f"{group}: swipe {n + 1} of {len(extents)}: hand out of view too long")
                # the hand coming back, up to where the next swipe starts
                until = extents[n + 1][0] if n + 1 < len(extents) else times[-1]
                stats.returns += add(
                    _window_ends(times, back + RETURN_NONE_AFTER_MS, until, NONE_STRIDE_MS), none, group
                )
            continue
        extent = swipe_extent(rec, i)
        if extent is None:
            stats.dropped.append(f"{group}: moved less than {MIN_SWIPE_TRAVEL} of the image")
            continue
        onset, done, back = extent
        if not add(_window_ends(rec.t_ms, done, min(onset + window_ms, back)), MOTION_CLASSES.index(seg.label), group):
            stats.dropped.append(f"{group}: hand out of view too long")
        stats.returns += add(_window_ends(times, back + RETURN_NONE_AFTER_MS, times[-1], NONE_STRIDE_MS), none, group)

    if LabelKind.MOTION in use:
        runs = list(enumerate(_pause_runs(rec.segment)))
        kept = [(n, run) for n, run in runs if not _after_row(rec, run[0])]
        stats.row_tails += len(runs) - len(kept)
        for n, (first, last) in kept:
            ends = _window_ends(rec.t_ms[first : last + 1], rec.t_ms[first] + window_ms, rec.t_ms[last], NONE_STRIDE_MS)
            stats.pauses += add(ends, none, f"{prefix}/pause{n + 1}")
    return stats


# ------------------------------------------------------------------------------------------------------ wind-ups
def ease(u: FloatArray) -> FloatArray:
    """From 0 to 1 as a hand moves: it starts and ends gently."""
    u = np.clip(u, 0, 1)
    return np.asarray(u**3 * (10 - 15 * u + 6 * u * u))


def wound_up(
    rec: Recording, segment: int, extent: tuple[float, float, float], *, share: float, lead_ms: float, hold_ms: float
) -> tuple[Recording, float]:
    """The recording with the hand swinging back before the swipe in ``segment``: the other way by ``share`` of the
    swipe's length, in ``lead_ms``, where it stays ``hold_ms``. The swipe then starts from there and ends where it did.
    Also when the hand starts to swing back."""
    onset, done, _ = extent
    along = SWIPE_DIRECTIONS[rec.segments[segment].label].astype(float)
    if not rec.mirrored:
        along = along * (-1, 1)
    t = rec.t_ms.astype(float)
    start, end = (rec.image[int(np.searchsorted(t, at))][_SWIPE_POINTS, :2].mean(axis=0) for at in (onset, done))
    size = float((end - start) @ along) / 0.8  # between 10% and 90% of it
    begins = onset - hold_ms - lead_ms
    back = np.where(t < onset, ease((t - begins) / lead_ms), 1 - ease((t - onset) / max(done - onset, 150)))
    image = rec.image.copy()
    image[..., :2] -= (share * size * back)[:, None, None] * along
    return dataclasses.replace(rec, image=image), begins


def wind_up_samples(rec: Recording, prefix: str, out: Samples, skip: frozenset[str] = frozenset()) -> None:
    """The cued swipes once more, each ``WIND_UPS`` times after a swing the other way, as people do before a flick;
    and as 'none' the hand before the swipe, as it was recorded and while it swings back.

    The people who recorded waited for a cue with the hand held out, so hardly any of their swipes has one. Without
    these, the model took the swing for a swipe the other way in up to half of them (DIFFICULTIES.md, 2026-12-26)."""
    rng = np.random.default_rng(zlib.crc32(prefix.encode()))
    none = MOTION_CLASSES.index(NONE)

    def add(version: Recording, ends: list[float], label: int, group: str) -> None:
        for end in ends:
            window = motion_window(version.t_ms, version.image, end, version.aspect, mirrored=version.mirrored)
            if window is not None:
                out.add(window, label, f"{prefix}/{group}")

    for i, seg in enumerate(rec.segments):
        if seg.label not in SWIPE_DIRECTIONS or seg.name.endswith(ROW_SUFFIX) or is_skipped(seg.name, skip):
            continue
        extent = swipe_extent(rec, i)
        if extent is None:
            continue
        onset, done, back = extent
        times = rec.t_ms[rec.segment == i]
        add(rec, _window_ends(times, times[0], onset)[::-3], none, f"{seg.name}/{BEFORE}")
        ends = _window_ends(rec.t_ms, done, min(onset + MOTION_SECONDS * 1000, back))
        for n in range(WIND_UPS):
            share = rng.uniform(0.15, 1.0 if n % 2 else 0.6)
            hold_ms = rng.uniform(30, 200) if rng.random() < 1 / 3 else 0.0
            lead_ms = rng.uniform(130, 450)
            version, begins = wound_up(rec, i, extent, share=share, lead_ms=lead_ms, hold_ms=hold_ms)
            some = np.sort(rng.permutation(len(ends))[:_WIND_UP_WINDOWS])
            add(version, [ends[k] for k in some], MOTION_CLASSES.index(seg.label), f"{seg.name}/{WOUND}{n + 1}")
            if share <= _LOOKS_LIKE_A_SWIPE:
                swinging = _window_ends(rec.t_ms, begins + lead_ms / 4, onset + (done - onset) / 4)
                add(version, swinging, none, f"{seg.name}/{WINDING}{n + 1}")


def followed(points: FloatArray) -> FloatArray:
    """How far down the hand is, from (n, 21, 3) points, as the app follows it (yeddin.application.swipes): the mean
    of the knuckles and the index fingertip."""
    return np.asarray((points[:, KNUCKLES, 1].mean(axis=1) + points[:, Landmark.INDEX_TIP, 1]) / 2)


Moments = tuple[float, float, float, float]  # when the hand of a cued swipe left, arrived, left again, was back (ms)


def gone_and_back(rec: Recording, segment: int) -> Moments | None:
    """When the hand of a cued swipe left, arrived, left again and was back, in ms; None if it didn't come back."""
    extent = swipe_extent(rec, segment)
    if extent is None:
        return None
    first = int(np.flatnonzero(rec.segment == segment)[0])
    part = np.arange(first, int(np.searchsorted(rec.t_ms, extent[2] + 1500)))
    part = part[rec.found()[part] & (rec.segment[part] != DISCARDED)]
    centre = rec.image[part][:, _SWIPE_POINTS, :2].mean(axis=1) * (1 if rec.mirrored else -1, 1)
    t, travel = rec.t_ms[part].astype(float), centre @ SWIPE_DIRECTIONS[rec.segments[segment].label]
    travel = travel - np.median(travel[t <= max(extent[0] - 60, t[0])])
    peak = int(np.argmax(np.where(t <= extent[2] + 1, travel, -np.inf)))
    there = np.flatnonzero(travel >= 0.95 * travel[peak])
    left = int(there[(there >= peak) & (t[there] <= extent[2] + 1)].max(initial=peak))
    after = np.flatnonzero(travel[left:] <= 0.12 * travel[peak])
    before = np.flatnonzero(travel[:peak] <= 0.05 * travel[peak])
    if not len(after) or not len(before):
        return None
    arrived = int(there[there <= peak][0])
    return float(t[before[-1]]), float(t[arrived]), float(t[left]), float(t[left + after[0]])


def replayed(
    rec: Recording, moments: Moments, lasts: tuple[float, float, float], creep: float
) -> tuple[Recording, tuple[float, float, float]]:
    """The recording with that swipe at another pace: ``lasts`` says how long the hand takes to go
    there, stays (it already comes back by the share ``creep``) and takes to come back, in ms. The clock is new: 0 is
    when the hand leaves. Also when it arrives, starts to come back and is back."""
    began, arrived, left, home = moments
    marks = np.cumsum((0.0, *lasts))
    t = np.arange(-MOTION_SECONDS * 1000 - 200, marks[-1] + 700, 1000 / 30)
    now = np.where(t < 0, began + t, np.interp(t, marks, (began, arrived, left + creep * (home - left), home)))
    now = np.where(t > marks[-1], home + t - marks[-1], now)
    seen = rec.found()
    when = rec.t_ms[seen].astype(float)
    points = rec.image[seen].reshape(len(when), -1)
    after = np.clip(np.searchsorted(when, now), 1, len(when) - 1)
    share = np.clip((now - when[after - 1]) / (when[after] - when[after - 1]), 0, 1)[:, None]
    image = (points[after - 1] * (1 - share) + points[after] * share).reshape(-1, *rec.image.shape[1:])
    image[(when[after] - when[after - 1] > 200) | (now < when[0]) | (now > when[-1])] = np.nan
    n = len(t)
    version = dataclasses.replace(
        rec, t_ms=t.round().astype(np.int64), image=image.astype(np.float32), segment=np.zeros(n, np.int16),
        world=np.full((n, *rec.world.shape[1:]), np.nan, np.float32), n_hands=np.ones(n, np.int8),
        handedness=np.full(n, str(rec.dominant_hand)), score=np.ones(n, np.float32),
    )  # fmt: skip
    return version, (float(marks[1]), float(marks[2]), float(marks[3]))


def run_up_samples(rec: Recording, prefix: str, out: Samples, skip: frozenset[str] = frozenset()) -> None:
    """The cued down swipes as flicks up with a run-up, and, as 'none', as down swipes from which the hand comes back.

    Both are the hand that goes down and comes back up; only the pace differs. Nobody was asked for a run-up, and
    people do it on their own: with the finger pointing up, there is no other way to flick up. Without these, the
    model took the run-up for a down swipe and the flick for the hand coming back (DIFFICULTIES.md, 2026-12-26).
    The run-up itself is left out: until the hand goes up again, it can't be told from a down swipe."""
    rng = np.random.default_rng(zlib.crc32(prefix.encode()) + 1)
    none, up = MOTION_CLASSES.index(NONE), MOTION_CLASSES.index("swipe_up")
    for i, seg in enumerate(rec.segments):
        if seg.label != "swipe_down" or seg.name.endswith(ROW_SUFFIX) or is_skipped(seg.name, skip):
            continue
        moments = gone_and_back(rec, i)
        if moments is None:
            continue
        for n in range(RUN_UPS + BACKS):
            quick = n < RUN_UPS
            for _ in range(50):
                sample = _paced(rec, moments, quick, rng)
                if sample is not None:
                    break
            else:
                continue
            version, (_, leaves, back) = sample
            ends = _window_ends(version.t_ms, leaves + 0.6 * (back - leaves), back + (350 if quick else 500))
            for k in np.sort(rng.permutation(len(ends))[:_RUN_UP_WINDOWS]):
                window = motion_window(version.t_ms, version.image, ends[k], version.aspect, mirrored=version.mirrored)
                if window is not None:
                    name = f"{RUN_UP if quick else BACK_UP}{n + 1}"
                    out.add(window, up if quick else none, f"{prefix}/{seg.name}/{name}")


def _paced(
    rec: Recording, moments: Moments, quick: bool, rng: np.random.Generator
) -> tuple[Recording, tuple[float, float, float]] | None:
    """The swipe between ``moments`` replayed at a pace drawn at random; None if that pace isn't clearly one or the
    other, a flick up or the hand coming back."""

    def fastest(version: Recording, first: float, last: float, way: int) -> float:
        part = (version.t_ms >= first - 40) & (version.t_ms <= last + 40) & version.found()
        return pace(version.t_ms[part], way * followed(version.image[part]) / palm)

    seen = (rec.t_ms >= moments[0] - 400) & (rec.t_ms <= moments[3]) & rec.found()
    hand = rec.image[seen][:, [Landmark.WRIST, Landmark.MIDDLE_MCP]] * (rec.aspect, 1, rec.aspect)
    palm = float(np.median(np.linalg.norm(hand[:, 1] - hand[:, 0], axis=1)))
    began, arrived, left, home = moments
    as_recorded = fastest(rec, began, arrived, 1), fastest(rec, left, home, -1)
    wanted = [np.exp(rng.uniform(*np.log(p))) for p in (_DOWN_PACE, _UP_PACE if quick else _BACK_PACE)]
    down_ms = max((arrived - began) * as_recorded[0] / wanted[0], 70)
    up_ms = (home - left) * as_recorded[1] / wanted[1]
    stay_ms = 0.0 if rng.random() < 1 / 3 else rng.uniform(*_STAYS_MS)
    creep = rng.uniform(0, 0.3) if stay_ms > 150 and rng.random() < 0.5 else 0.0
    version, marks = replayed(rec, moments, (down_ms, stay_ms, max(up_ms * (1 - creep), 70)), creep)
    down, up = fastest(version, 0, marks[0], 1), fastest(version, marks[1], marks[2], -1)
    like = quickness(up, down)
    return (version, marks) if (like >= QUICK if quick else like <= NOT_QUICK) else None


def ending(groups: npt.NDArray[np.str_], *endings: str) -> npt.NDArray[np.bool_]:
    """Which examples have a group that ends in one of these, whatever its number."""
    return np.array([g.rsplit("/", 1)[-1].rstrip("0123456789") in endings for g in groups.tolist()], bool)


def build(sources: list[Source], data: Path, out: Path) -> dict[str, object]:
    poses, motions = Samples(), Samples()
    used, dropped = [], []
    returns = pauses = row_swipes = row_tails = 0
    for source in sources:
        path = data / source.file
        rec = Recording.load(path)
        rec.meta.update({k: v for k, v in named(source.file).items() if k not in rec.meta})
        prefix = session_prefix(rec)
        if LabelKind.POSE in source.use:
            pose_samples(rec, prefix, poses, source.skip)
        stats = motion_samples(rec, prefix, source.use, motions, source.skip)
        if LabelKind.MOTION in source.use:
            wind_up_samples(rec, prefix, motions, source.skip)
            run_up_samples(rec, prefix, motions, source.skip)
        dropped += stats.dropped
        returns += stats.returns
        pauses += stats.pauses
        row_swipes += stats.row_swipes
        row_tails += stats.row_tails
        used.append(
            {
                "file": source.file,
                "sha256": sha256_of(path),
                "session": prefix,
                "use": sorted(source.use),
                "skip": sorted(source.skip),
            }
        )
    pose_x, pose_y, pose_group = poses.arrays((POSE_SIZE,))
    motion_x, motion_y, motion_group = motions.arrays((MOTION_STEPS, POSE_SIZE))
    meta: dict[str, object] = {
        "format": FORMAT,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "version": __version__,
        "features_version": FEATURES_VERSION,
        "motion_seconds": MOTION_SECONDS,
        "motion_steps": MOTION_STEPS,
        "pose_classes": list(POSE_CLASSES),
        "motion_classes": list(MOTION_CLASSES),
        "sources": used,
        "dropped": dropped,
        "none_from_returns": returns,
        "none_from_pauses": pauses,
        "swipes_in_rows": row_swipes,
        "pauses_after_rows_left_out": row_tails,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out,
        pose_x=pose_x,
        pose_y=pose_y,
        pose_group=pose_group,
        motion_x=motion_x,
        motion_y=motion_y,
        motion_group=motion_group,
        meta=np.asarray(json.dumps(meta)),
    )
    return meta


def print_summary(path: Path) -> None:
    with np.load(path) as z:
        meta = json.loads(str(z["meta"]))
        for kind in ("pose", "motion"):
            y, groups = z[f"{kind}_y"], z[f"{kind}_group"]
            sessions = sorted({"/".join(g.split("/")[:2]) for g in groups})
            print(f"\n{kind} samples: {len(y)}, input {z[f'{kind}_x'].shape[1:]}, sessions {sessions}")
            counts = Counter(int(v) for v in y)
            for n, name in enumerate(meta[f"{kind}_classes"]):
                segments = len({g for g, v in zip(groups, y, strict=True) if v == n})
                print(f"  {name:>14}  {counts[n]:>6} samples  from {segments:>3} segments")
    print(f"\n'none' also holds {meta['none_from_returns']} windows of the hand coming back after a swipe")
    print(f"and {meta['none_from_pauses']} windows from the pauses between steps.")
    print(f"{meta.get('swipes_in_rows', 0)} swipes came from rows of swipes.")
    print(f"{meta.get('pauses_after_rows_left_out', 0)} pauses right after a row were left out.")
    if meta["dropped"]:
        print("\nSwipes left out:")
        for line in meta["dropped"]:
            print(f"  {line}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--data", type=Path, default=data_dir(), help="folder the manifest paths are relative to")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = args.out or data_dir() / "datasets" / f"yeddin-{time.strftime('%Y%m%d-%H%M%S')}.npz"
    try:
        build(load_manifest(args.manifest), args.data, out)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Could not build the dataset: {exc}")
        return 1
    print(f"Saved {out}")
    print_summary(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
