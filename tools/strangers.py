"""Fifty people who move a pointing hand about, and never swipe or click: what does Yeddin see there?

    python tools/strangers.py FOLDER                      # swipes and clicks nobody made, by the 20 people for testing
    python tools/strangers.py FOLDER --pictures VIDEOS    # the same, looking at the fingertips in the pictures too
    python tools/strangers.py FOLDER --windows OUT.npz    # examples of "none" from the other 30, to train on:
                                                          # some of each person, and all that fool --model

The hands are those of IPN Hand (Benitez-Garcia et al., "IPN Hand: A Video Dataset and Benchmark for Real-Time
Continuous Hand Gesture Recognition", ICPR 2020), CC BY 4.0, https://gibranbenitez.github.io/IPN_Hand/. FOLDER holds
three downloads from there: the annotations (zip), the hand points found by MediaPipe (zip) and metadata.csv. The app
also sees in the picture whether the fingertips touch, so its clicks are only true with VIDEOS, the dataset's videos. A
third of those have a few frames fewer than hand points, so the points don't fit the picture; they are left out.

Its "throw left/right/up/down" are other movements than Yeddin's swipes (the hand closes, then flings open), so they
are never used, as swipes or as "none".
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import glob
import json
import math
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

from yeddin.application.gesture_control import ControlState
from yeddin.application.gesture_recognition import KNUCKLES, NONE, PoseGate, PoseRecognizer
from yeddin.application.swipes import StrokeSwipeDetector
from yeddin.bootstrap import build_controller
from yeddin.core.settings import Settings
from yeddin.domain.features import MOTION_SECONDS, MOTION_STEPS, POSE_SIZE, motion_window
from yeddin.domain.hand import Hand, Handedness, Landmark, TrackingResult
from yeddin.domain.ports import MouseButton, SystemKey
from yeddin.infrastructure.bundled_models import MOTION_MODEL, POSE_MODEL, load_bundled, load_touch
from yeddin.infrastructure.gesture_model import GestureModel
from yeddin.infrastructure.mediapipe_tracker import look_at

FPS, ASPECT = 30, 640 / 480
POINTING, THROWS = 1, (5, 6, 7, 8)  # classes, counted from 0 in the order of the dataset's page
TESTED = 20  # people never trained on, always the same
_INSIDE = 24  # frames before a swipe that must all be pointing, so that it isn't a throw or a click
_BEFORE_CLICK = 15  # the same before a click: the dataset has clicks of its own
_MOVES, _RESTS = 260, 60  # windows taken from each video: with a movement as big as a swipe's, and without
_BIG = 0.3  # palm lengths moved within 0.6 s
_FOOLED = 0.1  # the model thinks this likely, or more, that it is a swipe


@dataclass(frozen=True, slots=True)
class Video:
    name: str
    side: Handedness
    points: npt.NDArray[np.float32]  # (frames, 21, 3), NaN where no hand was found
    doing: npt.NDArray[np.int64]  # class of each frame, -1 between the annotated ones
    touch: npt.NDArray[np.float64] | None = None  # how surely thumb and index touch, if the pictures were looked at

    @property
    def person(self) -> str:
        return person(self.name)

    @property
    def seen(self) -> npt.NDArray[np.bool_]:
        return ~np.isnan(self.points[:, 0, 0])

    @property
    def t_ms(self) -> npt.NDArray[np.int64]:
        return np.rint(np.arange(len(self.points)) * 1000 / FPS).astype(np.int64)

    def hand(self, frame: int) -> Hand | None:
        if not self.seen[frame]:
            return None
        p = self.points[frame]
        return Hand(p, p, self.side, 1.0, ASPECT, None if self.touch is None else float(self.touch[frame]))


def _holding(folder: Path, part: str) -> tuple[Path, dict[str, str]]:
    """The zip in ``folder`` with files in a folder called ``part``, and those files by video."""
    for path in sorted(folder.glob("*.zip")):
        with zipfile.ZipFile(path) as z:
            found = {Path(n).stem: n for n in z.namelist() if part in Path(n).parts[:-1]}
        if found:
            return path, found
    raise FileNotFoundError(f"no zip with {part} in {folder}")


def hands(found: dict[str, Any], name: str) -> npt.NDArray[np.float32]:
    """One hand per frame: with two in the picture, the one nearest to where it was."""
    points = np.full((max(int(k[-10:-4]) for k in found), 21, 3), np.nan, np.float32)
    before: npt.NDArray[np.float32] | None = None
    for i in range(len(points)):
        there = (found.get(f"{name}_{i + 1:06d}.jpg") or {}).get("hand_landmarks") or []
        all_ = [np.array([h["landmarks"][str(j)] for j in range(21)], np.float32) for h in there]
        if all_:
            palms = [h[Landmark.MIDDLE_MCP, :2] for h in all_]
            nearest = 0 if before is None else int(np.argmin([np.linalg.norm(p - before) for p in palms]))
            points[i], before = all_[nearest], palms[nearest]
    return points


def load(folder: Path, name: str) -> Video:
    tracks, track = _holding(folder, "landmarks_mp_hands")
    notes, note = _holding(folder, "temporal_annotations")
    with zipfile.ZipFile(tracks) as z:
        points = hands(json.loads(z.read(track[name])), name)
    doing = np.full(len(points), -1)
    with zipfile.ZipFile(notes) as z:
        for line in filter(str.strip, z.read(note[name]).decode().splitlines()):
            kind, first, last = (int(v) for v in line.split(","))
            doing[first - 1 : last] = kind
    with (folder / "metadata.csv").open(encoding="utf-8") as f:
        used = next(row["Hand"].strip() for row in csv.DictReader(f) if row["Video Name"] == name)
    return Video(name, Handedness.RIGHT if used == "Right" else Handedness.LEFT, points, doing)


def film(pictures: Path, video: Video) -> cv2.VideoCapture | None:
    """The video itself, if it fits the hand points."""
    path = next((p for p in pictures.rglob(f"{glob.escape(video.name)}.*")), None)
    opened = cv2.VideoCapture(str(path)) if path else None
    fits = opened is not None and int(opened.get(cv2.CAP_PROP_FRAME_COUNT)) == len(video.points)
    return opened if fits else None


def looked_at(video: Video, film: cv2.VideoCapture) -> Video:
    """The same video, with what its pictures show of the fingertips."""
    reader, touch = load_touch(), np.zeros(len(video.points))
    for i in range(len(touch)):
        read, picture = film.read()
        hand = video.hand(i)
        if read and hand is not None:
            rgb = cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)
            touch[i] = look_at(hand, np.asarray(rgb, np.uint8), reader, mirrored=False).touch
    return dataclasses.replace(video, touch=touch)


def videos(folder: Path) -> list[str]:
    return sorted(_holding(folder, "landmarks_mp_hands")[1])


def person(video: str) -> str:
    return video.rsplit("_", 1)[0]


def split(names: list[str]) -> tuple[list[str], list[str]]:
    """The videos to train on and those to test on, no person in both."""
    people = sorted({person(n) for n in names})
    kept = set(np.random.default_rng(7).permutation(people)[len(people) - TESTED :].tolist())
    return [n for n in names if person(n) not in kept], [n for n in names if person(n) in kept]


def swipes_nobody_made(video: Video) -> tuple[float, int]:
    """Minutes with a pointing hand in the picture, and the swipes Yeddin saw in them."""
    detector = StrokeSwipeDetector(
        load_bundled(MOTION_MODEL),
        mirrored=False,
        gate=PoseGate(PoseRecognizer(load_bundled(POSE_MODEL), mirrored=False)),
    )
    pointing, t_ms, count = video.doing == POINTING, video.t_ms, 0
    for i, t in enumerate(t_ms):
        swipe = detector.update(int(t), video.hand(i))
        if swipe is not None:
            at = int(np.searchsorted(t_ms, swipe.seen_ms or t))
            count += bool(pointing[max(0, at - _INSIDE) : at + 1].all())
    return float((pointing & video.seen).sum()) / FPS / 60, count


class _Buttons:
    """The app's mouse and keyboard; it only notes which button was pressed when."""

    aspect = 16 / 9

    def __init__(self) -> None:
        self.t_ms = 0
        self.presses: list[tuple[int, MouseButton]] = []

    def press(self, button: MouseButton) -> None:
        self.presses.append((self.t_ms, button))

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None: ...
    def release(self, button: MouseButton) -> None: ...
    def scroll(self, units: int) -> None: ...
    def zoom(self, units: int) -> None: ...
    def end_zoom(self) -> None: ...
    def tap(self, key: SystemKey) -> None: ...
    def close(self) -> None: ...


def clicks_nobody_made(video: Video) -> tuple[int, int]:
    """The left and right buttons pressed by the whole app in mouse mode while this person only pointed."""
    settings, never = Settings(), math.inf
    control = dataclasses.replace(
        settings.control, enabled_on_start=True, dominant_hand=video.side,
        switch_hold_s=never, sleep_hold_s=never, sleep_after_s=never,
    )  # fmt: skip
    camera = dataclasses.replace(settings.camera, mirror=False)
    buttons = _Buttons()
    app = build_controller(dataclasses.replace(settings, control=control, camera=camera), buttons, buttons)
    app.go_to(ControlState.MOUSE)
    for i, t in enumerate(video.t_ms.tolist()):
        buttons.t_ms, hand = t, video.hand(i)
        app.update(TrackingResult(t, (hand,) if hand else (), 0.0))
    pointing, count = video.doing == POINTING, dict.fromkeys(MouseButton, 0)
    for t, button in buttons.presses:
        at = int(np.searchsorted(video.t_ms, t))
        count[button] += bool(pointing[max(0, at - _BEFORE_CLICK) : at + 1].all())
    return count[MouseButton.LEFT], count[MouseButton.RIGHT]


def none_windows(video: Video, model: GestureModel | None = None) -> npt.NDArray[np.float16]:
    """Inputs of the swipe model where this person moved without swiping: some, mostly those with a big movement, and
    all those that ``model`` takes for a swipe, or nearly."""
    points, n = video.points, len(video.points)
    flat = points * [ASPECT, 1, ASPECT]
    palm = np.nanmedian(np.linalg.norm(flat[:, Landmark.MIDDLE_MCP] - flat[:, Landmark.WRIST], axis=1))
    at = (flat[:, KNUCKLES, :2].mean(axis=1) + flat[:, Landmark.INDEX_TIP, :2]) / 2 / palm
    moved = np.zeros(n)
    for lag in (6, 9, 12, 18):
        moved[lag:] = np.maximum(moved[lag:], np.nan_to_num(np.abs(at[lag:] - at[:-lag]).max(axis=1)))
    length = int(np.ceil(MOTION_SECONDS * FPS)) + 2
    unusable = np.isin(video.doing, (-1, *THROWS))
    usable = np.array([k >= length and not unusable[k - length : k + 1].any() for k in range(n)]) & video.seen
    rng = np.random.default_rng(sum(map(ord, video.name)))
    picked = [
        rng.permutation(np.flatnonzero(usable & big))[:most]
        for big, most in ((moved > _BIG, _MOVES), (moved <= _BIG, _RESTS))
    ]
    chosen = set(np.concatenate(picked).tolist())
    t_ms, windows = video.t_ms, []
    for some in np.array_split(np.flatnonzero(usable) if model else np.sort(np.concatenate(picked)), n // 256 + 1):
        parts = [slice(k - length, k + 1) for k in some]
        made = [motion_window(t_ms[p], points[p], float(t_ms[p][-1]), ASPECT, mirrored=False) for p in parts]
        there = [(k, w) for k, w in zip(some.tolist(), made, strict=True) if w is not None]
        if not there:
            continue
        inputs = np.stack([w for _, w in there])
        keep = np.array([k in chosen for k, _ in there])
        if model:
            keep |= 1 - model.predict(inputs)[:, model.classes.index(NONE)] >= _FOOLED
        windows.append(inputs[keep].astype(np.float16))
    return np.concatenate(windows) if windows else np.empty((0, MOTION_STEPS, POSE_SIZE), np.float16)


def _measure(folder: Path, pictures: Path | None, name: str) -> tuple[str, float, int, int, int]:
    video = load(folder, name)
    if pictures:
        found = film(pictures, video)
        if found is None:
            return name, 0.0, 0, 0, 0
        video = looked_at(video, found)
    return name, *swipes_nobody_made(video), *clicks_nobody_made(video)


def _windows(folder: Path, model: Path | None, name: str) -> npt.NDArray[np.float16]:
    return none_windows(load(folder, name), GestureModel.load(model) if model else load_bundled(MOTION_MODEL))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pictures", type=Path, help="folder with the dataset's videos")
    parser.add_argument("--windows", type=Path, help="write the examples of the 30 training people to this file")
    parser.add_argument("--model", type=Path, help="the swipe model they should fool (the one in the app)")
    parser.add_argument("--videos", type=int, default=4, help="of each person (1 is quicker)")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    train, test = split(videos(args.folder))
    with ProcessPoolExecutor(args.jobs) as pool:
        if args.windows:
            found = list(pool.map(partial(_windows, args.folder, args.model), train))
            group = np.repeat([f"IPN/{n}/{NONE}" for n in train], [len(w) for w in found])
            np.savez_compressed(args.windows, motion_x=np.concatenate(found), motion_group=group)
            print(f"{len(group)} examples of {NONE!r} from {len(train)} videos: {args.windows}")
            return 0
        chosen = [n for i, n in enumerate(test) if sum(person(o) == person(n) for o in test[:i]) < args.videos]
        minutes: defaultdict[str, float] = defaultdict(float)
        swipes: defaultdict[str, int] = defaultdict(int)
        clicks = np.zeros(2, int)
        for name, m, s, *pressed in pool.map(partial(_measure, args.folder, args.pictures), chosen):
            if not m:
                continue
            minutes[person(name)] += m
            swipes[person(name)] += s
            clicks += pressed
    total, seen = sum(minutes.values()), sum(swipes.values())
    print(f"{len(minutes)} people pointed for {total:.1f} minutes and never swiped or clicked.")
    print(
        f"Yeddin saw {seen} swipes, {seen / total:.2f} a minute; none for {sum(not swipes[p] for p in minutes)} people."
    )
    left, right = clicks / total
    print(f"In mouse mode it clicked {left:.2f} times a minute with the left button and {right:.2f} with the right.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
