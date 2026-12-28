"""Plays the test recordings through the whole app, as it was at a version and as it is now, and compares.

    python tools/compare_versions.py                    # 1.3.1 against this code
    python tools/compare_versions.py --before v1.2.1
    python tools/compare_versions.py --before main --require-improvement

The last form requires every test file and checks scores per recording, including raw pose counts per class.
A tie, a trade-off or a change in the quick-pinch proxy fails. It cannot test image-based clicks.

tools/evaluate_models.py replays the models and the swipe rule. This one replays everything that decides what a hand
does (yeddin.application.gesture_control in swipe mode, for videos), with the models each version ships, so the pinch
counts too. The code of the other version comes from git; the recordings are the [[test]] ones of
dataset/recordings.toml, in %LOCALAPPDATA%/Yeddin. Nothing reaches the mouse or the keyboard.

- swipes found: cued swipes that did what they should;
- opposite swipes: found in the direction opposite to the one just asked for, as when the hand comes back;
- other swipes nobody asked for. A pinch flicked sideways changes track, as a swipe does, so where the step asks to
  drag quickly while pinching, a change of track isn't counted as one;
- play/pause nobody asked for: while pointing, swiping, resting or moving freely, where no pinch was asked;
- quick pinches found: in the mouse capture's step "pinch about once per second".
"""

from __future__ import annotations

import argparse
import dataclasses
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from build_dataset import MANIFEST, is_skipped
from evaluate_models import _LATE_MS, TestRecording, evaluate_motion, evaluate_poses, load_tests

import yeddin
from yeddin.application.gesture_control import ControlState
from yeddin.application.gesture_recognition import PoseRecognizer, Recognition
from yeddin.application.scrolling import NOTCH
from yeddin.bootstrap import build_controller
from yeddin.core.paths import data_dir
from yeddin.core.settings import Settings
from yeddin.domain.geometry import hand_features
from yeddin.domain.hand import TrackingResult
from yeddin.domain.ports import MouseButton, SystemKey
from yeddin.infrastructure.recordings import DISCARDED, NO_SEGMENT, Recording

ROOT = Path(__file__).resolve().parent.parent
BEFORE = "6fa583d"  # 1.3.1
OPPOSITE = {
    "swipe_left": "swipe_right",
    "swipe_right": "swipe_left",
    "swipe_up": "swipe_down",
    "swipe_down": "swipe_up",
}
PLAY = "play_pause"
_BACK_MS = 3000  # the hand comes back within this long after its step ended
_NEVER = 1e9
#: Steps in which no pinch was asked for.
_NO_PINCH = ("point", "point_still", "point_move", "idle", "natural", *OPPOSITE)
_MAY_PINCH = ("no_swipe/cursor", "no_swipe/pinch_drag")
_DRAGS = ("no_swipe/pinch_drag", "drag", "pinch_hold")
_SIDEWAYS = ("swipe_left", "swipe_right")

Action = tuple[int, str]  # when (ms), and "swipe_..." or PLAY
PoseCounts = dict[str, tuple[int, int]]  # class -> correct, tracked


# --------------------------------------------------------------------------------------------------- playing
class Desk:
    """Stands in for the mouse and the keyboard, and notes what swipes and quick pinches do."""

    def __init__(self, notches: int) -> None:
        self._wheel = notches * NOTCH
        self.t_ms = 0
        self.actions: list[Action] = []

    def tap(self, key: SystemKey) -> None:
        names = {
            SystemKey.NEXT_TRACK: "swipe_right",
            SystemKey.PREVIOUS_TRACK: "swipe_left",
            SystemKey.PLAY_PAUSE: PLAY,
        }
        if key in names:
            self.actions.append((self.t_ms, names[key]))

    def scroll(self, units: int) -> None:
        if abs(units) == self._wheel:  # a pinch that drags the page turns the wheel by smaller steps
            self.actions.append((self.t_ms, "swipe_up" if units < 0 else "swipe_down"))

    @property
    def aspect(self) -> float:
        return 16 / 9

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None: ...
    def press(self, button: MouseButton) -> None: ...
    def release(self, button: MouseButton) -> None: ...
    def zoom(self, units: int) -> None: ...
    def end_zoom(self) -> None: ...
    def close(self) -> None: ...


def play(path: Path) -> list[Action]:
    rec = Recording.load(path)
    settings = Settings()
    control = dataclasses.replace(
        settings.control, enabled_on_start=True, dominant_hand=rec.dominant_hand, swipes_for="videos",
        switch_hold_s=_NEVER, sleep_hold_s=_NEVER, sleep_after_s=_NEVER, mute_hold_s=_NEVER,  # it stays in swipe mode
    )  # fmt: skip
    camera = dataclasses.replace(settings.camera, mirror=rec.mirrored)
    desk = Desk(control.swipe_notches)
    app = build_controller(dataclasses.replace(settings, control=control, camera=camera), desk, desk)
    app.go_to(ControlState.SWIPE)
    for t, hand in zip(rec.t_ms.tolist(), rec.hands(), strict=True):
        desk.t_ms = int(t)
        status = app.update(TrackingResult(int(t), () if hand is None else (hand,), 0.0))
        if status.state is not ControlState.SWIPE:
            raise RuntimeError(f"{path.name}: left the swipe mode at {t} ms")
    return desk.actions


def pose_counts(path: Path, skip: frozenset[str]) -> PoseCounts:
    """Use the version under test for both its features and its shipped pose model."""
    from yeddin.infrastructure.bundled_models import POSE_MODEL, load_bundled

    rec = Recording.load(path)
    model = PoseRecognizer(load_bundled(POSE_MODEL), mirrored=rec.mirrored)
    result = evaluate_poses(rec, model, skip)
    return {name: (right, n) for name, (right, n) in result["per_class_frames"].items()}


def play_all(files: Sequence[Path], out: Path, workers: int, poses: dict[str, list[str]]) -> None:
    """Runs in a process of its own, with the version to test first on its path."""
    with ProcessPoolExecutor(workers) as pool:
        actions = dict(zip([f.as_posix() for f in files], pool.map(play, files), strict=True))
    counts = {f: pose_counts(Path(f), frozenset(skip)) for f, skip in poses.items()}
    result = {"code": str(Path(yeddin.__file__).resolve()), "actions": actions, "poses": counts}
    out.write_text(json.dumps(result), encoding="utf-8")


def play_version(
    source: Path, files: Sequence[Path], work: Path, workers: int, poses: dict[str, list[str]]
) -> tuple[dict[str, list[Action]], dict[str, PoseCounts]]:
    out = work / "actions.json"
    env = {**os.environ, "PYTHONPATH": str(source), "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
    listed = work / "files.json"
    listed.write_text(json.dumps({"files": [str(f) for f in files], "poses": poses}), encoding="utf-8")
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--play",
        str(listed),
        str(out),
        "--workers",
        str(workers),
    ]
    subprocess.run(command, env=env, check=True)  # noqa: S603 - this file, with this Python
    result = json.loads(out.read_text(encoding="utf-8"))
    if not Path(result["code"]).is_relative_to(source.resolve()):
        raise RuntimeError(f"played {result['code']}, not the code in {source}")
    actions = {f: [(int(t), str(a)) for t, a in rows] for f, rows in result["actions"].items()}
    counts = {f: {label: (ok, n) for label, (ok, n) in row.items()} for f, row in result["poses"].items()}
    return actions, counts


def code_of(version: str, into: Path) -> Path:
    command = ["git", "archive", version, "src"]
    done = subprocess.run(command, cwd=ROOT, check=False, capture_output=True)  # noqa: S603
    if done.returncode:
        raise RuntimeError(f"git doesn't have {version} here: {done.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
        tar.extractall(into, filter="data")
    return into / "src"


# --------------------------------------------------------------------------------------------------- scoring
@dataclasses.dataclass
class Score:
    asked: int = 0
    found: int = 0
    opposite: int = 0
    other: int = 0
    plays: int = 0
    pinches: int = 0

    def __add__(self, other: Score) -> Score:
        mine, theirs = dataclasses.astuple(self), dataclasses.astuple(other)
        return Score(*(a + b for a, b in zip(mine, theirs, strict=True)))


def score(rec: Recording, test: TestRecording, actions: Sequence[Action]) -> Score:
    s = Score()
    for t, action in actions:
        if action == PLAY:
            name, label = _step(rec, t)
            s.plays += (label in _NO_PINCH or label == "no_swipe") and name not in _MAY_PINCH
            s.pinches += name == "pinch_index" and "natural" in test.use  # only the mouse capture asks for quick ones
    swipes = [
        (t, Recognition(a, 1.0, t))
        for t, a in actions
        if a != PLAY and not (a in _SIDEWAYS and _step(rec, t, after_ms=_LATE_MS)[0] in _DRAGS)
    ]
    if "motion" in test.use:
        m = evaluate_motion(rec, swipes, test.skip)
        s.asked, s.found = m["cued"], m["found"]
        s.opposite = sum(_goes_back(rec, test, t, r.label) for t, r in swipes)
        s.other = m["detected"] - s.found - s.opposite
    elif "natural" in test.use:
        s.other = len(swipes)
    return s


def _step(rec: Recording, t: int, after_ms: int = 0) -> tuple[str, str]:
    """The name and the label of the step at ``t``, or that ended up to ``after_ms`` before; empty in a pause or a
    dropped attempt."""
    segment = int(rec.segment[min(int(np.searchsorted(rec.t_ms, t)), len(rec.t_ms) - 1)])
    if segment == NO_SEGMENT and after_ms:
        return _step(rec, t - after_ms)
    return (rec.segments[segment].name, rec.segments[segment].label) if segment >= 0 else ("", "")


def _goes_back(rec: Recording, test: TestRecording, t: int, label: str) -> bool:
    """Is this swipe the opposite of the one just asked for? In its step, or soon after it."""
    k = min(int(np.searchsorted(rec.t_ms, t)), len(rec.t_ms) - 1)
    if rec.segment[k] == DISCARDED:
        return False
    asked = [i for i, s in enumerate(rec.segments) if s.label in OPPOSITE]
    before = np.flatnonzero(np.isin(rec.segment[: k + 1], asked))
    if not len(before) or t - int(rec.t_ms[before[-1]]) > _BACK_MS:
        return False
    last = rec.segments[int(rec.segment[before[-1]])]
    return label == OPPOSITE[last.label] and not is_skipped(last.name, test.skip)


def quick_pinches_made(rec: Recording) -> int:
    """How often thumb and index met for half a second at most in the step that asks for it, by their distance."""
    made, closed_at = 0, None
    hands = rec.hands()
    for k in np.flatnonzero([s >= 0 and rec.segments[s].name == "pinch_index" for s in rec.segment]):
        hand = hands[k]
        if hand is None:
            continue
        apart, t = hand_features(hand).touch_index, int(rec.t_ms[k])
        if closed_at is None and apart <= 0.20:
            closed_at = t
        elif closed_at is not None and apart >= 0.40:
            made += t - closed_at <= 500
            closed_at = None
    return made


ROWS = (  # what, whether more is better
    ("swipes found", "found", True),
    ("opposite swipes (the hand coming back)", "opposite", False),
    ("other swipes nobody asked for", "other", False),
    ("play/pause nobody asked for", "plays", False),
    ("quick pinches found", "pinches", True),
)


def verdict(before: Score, now: Score) -> str:
    changes = [(getattr(now, key) - getattr(before, key)) * (1 if more else -1) for _, key, more in ROWS]
    if min(changes) >= 0:
        return "better" if max(changes) > 0 else "the same"
    return "worse" if max(changes) <= 0 else "better in some, worse in others"


@dataclasses.dataclass
class Replay:
    scores: dict[str, Score]
    poses: dict[str, PoseCounts]

    @property
    def total(self) -> Score:
        return sum(self.scores.values(), start=Score())


def objections(before: Replay, now: Replay) -> list[str]:
    """A gain in one recording, class or measure cannot pay for a loss in another."""
    if before.scores.keys() != now.scores.keys() or before.poses.keys() != now.poses.keys():
        return ["different recordings"]
    problems = []
    improved = False
    for file, old in before.scores.items():
        new = now.scores[file]
        if old.asked != new.asked:
            problems.append(f"{file}: different numbers of cues")
        for label, key, more in ROWS:
            a, b = getattr(old, key), getattr(new, key)
            if a == b:
                continue
            # No labelled touch times here. Extra play/pause events could be duplicates.
            if key == "pinches" or (b > a) != more:
                problems.append(f"{file}: {label} {a} -> {b}")
            else:
                improved = True
    for file, counts in before.poses.items():
        current = now.poses[file]
        if not counts or counts.keys() != current.keys():
            problems.append(f"{file}: missing or different pose classes")
            continue
        for label, (right, n) in counts.items():
            hit, total = current[label]
            if not n or total != n or hit < right:
                problems.append(f"{file}: {label} {right}/{n} -> {hit}/{total}")
            improved |= hit > right
    if not improved:
        problems.append("no measured improvement")
    return problems


# ------------------------------------------------------------------------------------------------------ main
def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--before", help="a tag, branch or commit of this repository")
    parser.add_argument(
        "--require-improvement", action="store_true", help="fail on ties, regressions and missing files"
    )
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--data", type=Path, default=data_dir(), help="folder the manifest paths are relative to")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--play", nargs=2, type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.play:
        inputs = json.loads(args.play[0].read_text(encoding="utf-8"))
        play_all([Path(f) for f in inputs["files"]], args.play[1], args.workers, inputs["poses"])
        return 0

    if args.require_improvement and not args.before:
        parser.error("--require-improvement needs an explicit --before revision")
    args.before = args.before or BEFORE
    listed = load_tests(args.manifest)
    tests = [t for t in listed if (args.data / t.file).exists()]
    if not tests:
        print(f"None of the {len(listed)} test recordings is in {args.data}")
        return 1
    if len(tests) < len(listed):
        print(f"{len(listed) - len(tests)} of the {len(listed)} test recordings aren't in {args.data}")
        if args.require_improvement:
            return 1
    files = [args.data / t.file for t in tests]
    poses = {
        file.as_posix(): sorted(test.skip)
        for test, file in zip(tests, files, strict=True)
        if args.require_improvement and "pose" in test.use
    }
    results, touched = [], 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        for name, source in ((args.before, code_of(args.before, work / "before")), ("this code", ROOT / "src")):
            print(f"Playing {len(files)} recordings through {name}...", flush=True)
            began = time.perf_counter()
            played, counts = play_version(source, files, work, args.workers, poses)
            print(f"  {time.perf_counter() - began:.0f} s")
            scores = {
                test.file: score(Recording.load(file), test, played[file.as_posix()])
                for test, file in zip(tests, files, strict=True)
            }
            results.append(
                Replay(
                    scores,
                    {t.file: counts[f.as_posix()] for t, f in zip(tests, files, strict=True) if f.as_posix() in poses},
                )
            )
    for test, file in zip(tests, files, strict=True):
        if "natural" in test.use:
            touched += quick_pinches_made(Recording.load(file))
    before, now = (r.total for r in results)
    print(f"\n{'':42s}{args.before:>12s}{'this code':>12s}")
    for what, key, _ in ROWS:
        of = {"found": f"  of {now.asked}", "pinches": f"  of {touched}"}.get(key, "")
        print(f"{what:42s}{getattr(before, key):12d}{getattr(now, key):12d}{of}")
    print(f"\nOn these action totals this code is {verdict(before, now)}.")
    if args.require_improvement:
        problems = objections(*results)
        if problems:
            print("Comparison failed.", *problems, sep="\n")
            return 1
        print("Improved on the measured scores. Camera-based clicks still need a separate test.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Could not compare: {exc}") from None
