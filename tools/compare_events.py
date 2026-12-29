"""Plays the test recordings through two versions of the whole app, and names every action that differs.

    python tools/compare_events.py --before main

tools/compare_versions.py counts. Two versions can count the same and still do different things: one swipe that worked
is lost while another starts to work, or every swipe comes 0.3 s later. So this one pairs the actions of both versions,
one to one, and lists each that only one of them does, and each that comes later or earlier.

Every recording is played three times: in swipe mode, in mouse mode, and asleep. It passes when

- no action that was asked for is lost, or comes more than a picture later;
- no action that nobody asked for is new, and nothing else changes that the recordings can't judge;
- something gets better, in at least two recordings. One recording that gains can be luck.

Needs all test recordings of dataset/recordings.toml. Nothing reaches the mouse or the keyboard.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
from build_dataset import MANIFEST, in_view, is_skipped, swipe_extents
from compare_versions import _DRAGS, _MAY_PINCH, _NO_PINCH, OPPOSITE, PLAY, ROOT, _step, code_of
from evaluate_models import _LATE_MS, TestRecording, load_tests
from record_gestures import ROW_SUFFIX

import yeddin
from yeddin.application.gesture_control import ControlState
from yeddin.application.scrolling import NOTCH
from yeddin.bootstrap import build_controller
from yeddin.core.paths import data_dir
from yeddin.core.settings import Settings
from yeddin.domain.hand import TrackingResult
from yeddin.domain.ports import MouseButton, SystemKey
from yeddin.infrastructure.recordings import DISCARDED, NO_SEGMENT, Recording

MODES = ("swipe", "mouse", "asleep")
SAME_MS = 500  # further apart, two actions aren't the same one
LATER_MS = 40  # a picture, and a little for the clock
LEAST_RECORDINGS = 2  # that have to gain
_PAUSE_MS = 500  # a page that stands still for this long, then moves again, is scrolled anew
_NEVER = 1e9
_TAPS = {SystemKey.NEXT_TRACK: "swipe_right", SystemKey.PREVIOUS_TRACK: "swipe_left", SystemKey.PLAY_PAUSE: PLAY}

Action = tuple[int, str]  # when (ms), what


# --------------------------------------------------------------------------------------------------- playing
class Desk:
    """Stands in for the mouse and the keyboard, and notes everything."""

    aspect = 16 / 9

    def __init__(self, notches: int) -> None:
        self._wheel, self._scrolled = notches * NOTCH, -_PAUSE_MS
        self.t_ms = 0
        self.actions: list[Action] = []
        self.path = hashlib.sha256()  # of the cursor

    def note(self, what: str) -> None:
        self.actions.append((self.t_ms, what))

    def tap(self, key: SystemKey) -> None:
        self.note(_TAPS.get(key, key.name.lower()))

    def scroll(self, units: int) -> None:
        way = "up" if units < 0 else "down"
        if abs(units) == self._wheel:
            self.note(f"swipe_{way}")
            return
        if self.t_ms - self._scrolled >= _PAUSE_MS:
            self.note(f"scroll {way}")
        self._scrolled = self.t_ms

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        self.path.update(f"{self.t_ms} {x:.6f} {y:.6f};".encode())

    def press(self, button: MouseButton) -> None:
        self.note(f"press {button.name.lower()}")

    def release(self, button: MouseButton) -> None:
        self.note(f"release {button.name.lower()}")

    def zoom(self, units: int) -> None:
        self.note("zoom in" if units > 0 else "zoom out")

    def end_zoom(self) -> None: ...
    def close(self) -> None: ...


def play(path: Path, mode: str) -> tuple[list[Action], str]:
    """Everything the app does with this recording, and a fingerprint of the cursor's path."""
    rec = Recording.load(path)
    settings = Settings()
    control = dataclasses.replace(
        settings.control, enabled_on_start=True, dominant_hand=rec.dominant_hand, swipes_for="videos"
    )
    if mode == "swipe":  # and it stays there
        control = dataclasses.replace(
            control, switch_hold_s=_NEVER, sleep_hold_s=_NEVER, sleep_after_s=_NEVER, mute_hold_s=_NEVER
        )
    camera = dataclasses.replace(settings.camera, mirror=rec.mirrored)
    desk = Desk(control.swipe_notches)
    app = build_controller(dataclasses.replace(settings, control=control, camera=camera), desk, desk)
    if mode != "asleep":
        app.go_to(ControlState.SWIPE if mode == "swipe" else ControlState.MOUSE)
    state = None
    for t, hand in zip(rec.t_ms.tolist(), rec.hands(), strict=True):
        desk.t_ms = int(t)
        status = app.update(TrackingResult(int(t), () if hand is None else (hand,), 0.0))
        if state not in (None, status.state):
            desk.note(f"to {status.state.name.lower()}")
        state = status.state
    return desk.actions, desk.path.hexdigest()


def _play_one(job: tuple[str, str]) -> tuple[list[Action], str]:
    return play(Path(job[0]), job[1])


def play_version(source: Path, files: Sequence[Path], work: Path, workers: int) -> dict[str, tuple[list[Action], str]]:
    """In a process of its own, with that version first on its path. The keys are "mode file"."""
    listed, out = work / "files.json", work / "actions.json"
    listed.write_text(json.dumps([str(f) for f in files]), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(source), "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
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
    return {key: ([(int(t), str(a)) for t, a in actions], path) for key, (actions, path) in result["played"].items()}


# ------------------------------------------------------------------------------------------------- comparing
def pairs(before: Sequence[Action], now: Sequence[Action]) -> Iterator[tuple[Action | None, Action | None]]:
    """Each action of one version with the same one of the other, or with None. The earliest that fits is taken, which
    pairs as many as possible."""
    waiting: dict[str, list[Action]] = defaultdict(list)
    for action in sorted(now):
        waiting[action[1]].append(action)
    for old in sorted(before):
        queue = waiting[old[1]]
        while queue and queue[0][0] < old[0] - SAME_MS:
            yield None, queue.pop(0)
        yield old, queue.pop(0) if queue and queue[0][0] <= old[0] + SAME_MS else None
    for queue in waiting.values():
        yield from ((None, new) for new in queue)


def asked(rec: Recording, test: TestRecording, mode: str, actions: Sequence[Action]) -> dict[Action, bool | None]:
    """Was this action asked for? None where the recording can't say. A step asks for one swipe, or for as many as the
    hand made in a row, so one more in it was not asked for."""
    result: dict[Action, bool | None] = {}
    done = Counter[str]()
    for action in sorted(actions):
        t, what = action
        result[action] = None
        name, label = _step(rec, t, after_ms=_LATE_MS)
        segment = int(rec.segment[min(int(np.searchsorted(rec.t_ms, t)), len(rec.t_ms) - 1)])
        if mode != "swipe" or segment == DISCARDED or is_skipped(name, test.skip):
            continue
        if what == PLAY and (label in _NO_PINCH or name.startswith("no_swipe")) and name not in _MAY_PINCH:
            result[action] = False
        elif what in OPPOSITE and label in OPPOSITE:
            result[action] = what == label and done[name] < _swipes_in(rec, name)
            done[name] += bool(result[action])
        elif what in OPPOSITE and name not in _DRAGS and not _just_after_row(rec, t):
            result[action] = False
    return result


def _swipes_in(rec: Recording, name: str) -> int:
    if not name.endswith(ROW_SUFFIX):
        return 1
    steps = [i for i, s in enumerate(rec.segments) if s.name == name]
    return sum(in_view(rec, done) for i in steps for _, done, _ in swipe_extents(rec, i))


def _just_after_row(rec: Recording, t: int) -> bool:
    """In the pause after a row the hand was often still swiping."""
    before = rec.segment[: int(np.searchsorted(rec.t_ms, t)) + 1]
    steps = before[before >= 0]
    return bool(len(steps)) and before[-1] == NO_SEGMENT and rec.segments[int(steps[-1])].name.endswith(ROW_SUFFIX)


@dataclasses.dataclass
class Difference:
    better: list[str] = dataclasses.field(default_factory=list)
    worse: list[str] = dataclasses.field(default_factory=list)
    same: int = 0


def compare(
    rec: Recording, test: TestRecording, mode: str, before: Sequence[Action], now: Sequence[Action]
) -> Difference:
    found = Difference()
    was, is_now = asked(rec, test, mode, before), asked(rec, test, mode, now)
    for old, new in pairs(before, now):
        action = old or new
        assert action is not None  # noqa: S101 - one of the two is there
        wanted = (was if old else is_now)[action]
        where = f"{action[1]} at {action[0] / 1000:.2f} s ({_step(rec, action[0], after_ms=_LATE_MS)[0] or 'no step'})"
        if old and new:
            later = new[0] - old[0]
            if was[old] != is_now[new]:
                (found.better if is_now[new] else found.worse).append(f"another meaning: {where}")
            elif abs(later) <= LATER_MS:
                found.same += 1
            elif later < 0 and wanted:
                found.better.append(f"{-later} ms earlier: {where}")
            else:
                found.worse.append(f"{abs(later)} ms {'later' if later > 0 else 'earlier'}: {where}")
        elif old:
            (found.better if wanted is False else found.worse).append(f"gone: {where}")
        else:
            (found.better if wanted else found.worse).append(f"new: {where}")
    return found


def verdict(differences: dict[str, Difference]) -> list[str]:
    """Why this code doesn't pass; empty when it does. The keys are "mode file"."""
    problems = [f"{key}: {line}" for key, d in differences.items() for line in d.worse]
    gaining = {key.split(" ", 1)[1] for key, d in differences.items() if d.better}
    if len(gaining) < LEAST_RECORDINGS:
        problems.append(f"better in {len(gaining)} recordings, {LEAST_RECORDINGS} are needed")
    return problems


# ------------------------------------------------------------------------------------------------------ main
def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--before", default="main", help="a tag, branch or commit of this repository")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--data", type=Path, default=data_dir(), help="folder the manifest paths are relative to")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--play", nargs=2, type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.play:
        jobs = [(f, mode) for f, mode in product(json.loads(args.play[0].read_text(encoding="utf-8")), MODES)]
        with ProcessPoolExecutor(args.workers) as pool:
            played = {f"{mode} {f}": result for (f, mode), result in zip(jobs, pool.map(_play_one, jobs), strict=True)}
        code = str(Path(yeddin.__file__).resolve())
        args.play[1].write_text(json.dumps({"code": code, "played": played}), encoding="utf-8")
        return 0

    tests = load_tests(args.manifest)
    missing = [t.file for t in tests if not (args.data / t.file).exists()]
    if missing or not tests:
        print(f"{len(missing)} of the {len(tests)} test recordings aren't in {args.data}")
        return 1
    files = [args.data / t.file for t in tests]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        sources = (code_of(args.before, work / "before"), ROOT / "src")
        before, now = (play_version(source, files, work, args.workers) for source in sources)

    differences, moved, total = {}, 0, Counter[str]()
    for (test, file), mode in product(zip(tests, files, strict=True), MODES):
        (old, old_path), (new, new_path) = before[f"{mode} {file}"], now[f"{mode} {file}"]
        found = compare(Recording.load(file), test, mode, old, new)
        differences[f"{mode} {test.file}"] = found
        moved += old_path != new_path
        total.update(before=len(old), now=len(new), same=found.same, better=len(found.better), worse=len(found.worse))
    print(f"{total['before']} actions in {args.before}, {total['now']} in this code, {total['same']} the same")
    print(f"The cursor takes another path in {moved} of {len(differences)} replays")
    for heading, lines in (
        ("Better", [f"{key}: {line}" for key, d in differences.items() for line in d.better]),
        ("In the way", problems := verdict(differences)),
    ):
        print(f"\n{heading}: {len(lines)}", *lines, sep="\n  ")
    print("\nThis code", "doesn't pass." if problems else "passes. Clicks need the picture, and a check of their own.")
    return 1 if problems else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Could not compare: {exc}") from None
