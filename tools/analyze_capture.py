"""Measure a capture made with ``tools/capture.py`` and replay it through the real mouse controller.

    python tools/analyze_capture.py                       # latest capture
    python tools/analyze_capture.py path/to/capture.npz

Reports, per phase: tracking quality, landmark jitter, pinch distances, the clicks the controller would have sent,
and how the cursor filter and pinch thresholds trade steadiness against lag and false clicks.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from yeddin.application.gesture_control import ControlState, GestureController
from yeddin.application.mouse_control import (
    knuckle_centre,
    map_to_region,
    view_region,
)
from yeddin.core.paths import data_dir
from yeddin.core.settings import ControlSettings
from yeddin.domain.filters import OneEuroFilter
from yeddin.domain.geometry import HandFeatures, hand_features
from yeddin.domain.gestures import Pose, RulePoseClassifier
from yeddin.domain.hand import Hand, Landmark, TrackingResult
from yeddin.domain.ports import MouseButton, SystemKey
from yeddin.infrastructure.recordings import Recording, latest

READY = -1
SMOOTH_WINDOW = 9  # frames (0.3 s at 30 fps) for the drift-free reference signal
MOUSE_PHASES = ("open_palm", "point_still", "point_move", "pinch_index", "pinch_middle", "drag", "natural")
STILL_PHASES = ("open_palm", "point_still")
NO_CLICK_PHASES = ("open_palm", "point_still", "point_move", "natural")


Capture = Recording


def defaults_for(cap: Recording) -> ControlSettings:
    """The current default settings, with the hand the user chose when recording."""
    return ControlSettings(dominant_hand=cap.dominant_hand)


def load(path: Path) -> Recording:
    return Recording.load(path)


def latest_capture() -> Path:
    path = latest((data_dir() / "captures").glob("capture-*.npz"))
    if path is None:
        raise SystemExit("No capture found. Record one with: python tools/capture.py")
    return path


# ---------------------------------------------------------------------------------------------------- measures
def centered_mean(x: np.ndarray, window: int = SMOOTH_WINDOW) -> np.ndarray:
    """Non-causal moving average (no lag): the 'intended' position, with landmark noise removed."""
    kernel = np.ones(window) / window
    pad = window // 2
    padded = np.pad(x, ((pad, pad), (0, 0)), mode="edge")
    return np.stack([np.convolve(padded[:, j], kernel, mode="valid") for j in range(x.shape[1])], axis=1)


def percentiles(values: np.ndarray) -> str:
    return "/".join(f"{v:.2f}" for v in np.percentile(values, (5, 50, 95))) if len(values) else "-"


def rms(error: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.sum(error**2, axis=1)))) if len(error) else float("nan")


def jitter(points: np.ndarray) -> float:
    """RMS distance between the signal and its own smoothed version (same units as ``points``)."""
    return rms(points - centered_mean(points))


class Recorder:
    aspect = 16 / 9

    def __init__(self) -> None:
        self.frame = 0
        self.moves: dict[int, tuple[float, float]] = {}
        self.presses: list[tuple[int, MouseButton]] = []

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        self.moves[self.frame] = (x, y)

    def press(self, button: MouseButton) -> None:
        self.presses.append((self.frame, button))

    def release(self, button: MouseButton) -> None:
        pass

    def scroll(self, units: int) -> None:
        pass

    def zoom(self, units: int) -> None:
        pass

    def end_zoom(self) -> None:
        pass

    def close(self) -> None:
        pass

    def tap(self, key: SystemKey) -> None:
        pass


@dataclass(frozen=True)
class Replay:
    presses: list[tuple[int, MouseButton]]
    cursor: dict[int, tuple[float, float]]
    states: list[ControlState]


def replay(cap: Capture, settings: ControlSettings, hands: list[Hand | None]) -> Replay:
    settings = dataclasses.replace(settings, enabled_on_start=True)
    pointer = Recorder()
    ctrl = GestureController(settings, pointer, pointer, RulePoseClassifier(), None, mirrored=cap.mirrored)
    states = []
    for i, hand in enumerate(hands):
        pointer.frame = i
        states.append(ctrl.update(TrackingResult(int(cap.t_ms[i]), (hand,) if hand else (), 0.0)).state)
    return Replay(pointer.presses, pointer.moves, states)


def click_drift(r: Replay, feats: list[HandFeatures | None], sw: int, sh: int, open_above: float = 0.6) -> float:
    """Median cursor move between the last 'hand open' frame before each press and the press itself."""
    moves = []
    for frame, button in r.presses:
        for k in range(frame - 1, max(frame - 30, 0), -1):
            f = feats[k]
            if f is None or k not in r.cursor or frame not in r.cursor:
                break
            if (f.pinch_index if button is MouseButton.LEFT else f.pinch_middle) > open_above:
                (x0, y0), (x1, y1) = r.cursor[k], r.cursor[frame]
                moves.append(float(np.hypot((x1 - x0) * sw, (y1 - y0) * sh)))
                break
    return float(np.median(moves)) if moves else float("nan")


@dataclass(frozen=True)
class PhaseReplay:
    left: int
    right: int
    sleeps: int
    first_sleep_s: float  # seconds into the phase, NaN if it never slept


def replay_phase(cap: Capture, settings: ControlSettings, hands: list[Hand | None], name: str) -> PhaseReplay | None:
    """Replay one phase on its own, starting in mouse mode (woken by the capture's first open palm, held)."""
    classifier = RulePoseClassifier()
    wake = next(
        (
            h
            for h in hands
            if h is not None
            and h.handedness is settings.dominant_hand
            and classifier.classify(h, hand_features(h)) is Pose.OPEN_PALM
        ),
        None,
    )
    if wake is None:
        return None
    pointer = Recorder()
    ctrl = GestureController(
        dataclasses.replace(settings, enabled_on_start=True),
        pointer,
        pointer,
        classifier,
        None,
        mirrored=cap.mirrored,
    )
    idx = np.flatnonzero(cap.mask(name))
    t0 = int(cap.t_ms[idx[0]])
    # Wake with a real hold just before the phase (a zero hold would let any open palm switch to swipe mode).
    wake_ms = int(settings.wake_hold_s * 1000) + 100
    for t in range(t0 - wake_ms - 100, t0 - 99, 33):
        ctrl.update(TrackingResult(t, (wake,), 0.0))
    sleeps, first_sleep, previous = 0, float("nan"), ControlState.MOUSE
    for i in idx:
        hand = hands[i]
        pointer.frame = int(i)
        state = ctrl.update(TrackingResult(int(cap.t_ms[i]), (hand,) if hand else (), 0.0)).state
        if previous is ControlState.MOUSE and state is ControlState.SLEEPING:
            sleeps += 1
            if sleeps == 1:
                first_sleep = (int(cap.t_ms[i]) - t0) / 1000
        previous = state
    left = sum(1 for _, b in pointer.presses if b is MouseButton.LEFT)
    return PhaseReplay(left, len(pointer.presses) - left, sleeps, first_sleep)


def presses_in(r: Replay, mask: np.ndarray, button: MouseButton) -> int:
    return sum(1 for frame, b in r.presses if b is button and mask[frame])


# ----------------------------------------------------------------------------------------------------- report
def table(headers: Iterable[str], rows: Iterable[Iterable[object]]) -> str:
    cells = [[str(h) for h in headers], *[[f"{c:.2f}" if isinstance(c, float) else str(c) for c in r] for r in rows]]
    widths = [max(len(row[i]) for row in cells) for i in range(len(cells[0]))]
    lines = ["  ".join(c.rjust(w) for c, w in zip(row, widths, strict=True)) for row in cells]
    return "\n".join([lines[0], "  ".join("-" * w for w in widths), *lines[1:]])


def report(cap: Capture) -> None:
    overview(cap)
    if set(MOUSE_PHASES) <= set(cap.segment_names):
        mouse_report(cap)


def overview(cap: Capture) -> None:
    """Sections that apply to any recording script."""
    s = defaults_for(cap)
    found = cap.found()
    hands = cap.hands()
    feats = [hand_features(h) if h else None for h in hands]
    classifier = RulePoseClassifier()
    seconds = (cap.t_ms[-1] - cap.t_ms[0]) / 1000
    print(f"Capture: {len(cap.t_ms)} frames in {seconds:.0f} s ({len(cap.t_ms) / seconds:.1f} fps)\n")
    print("== Per phase: tracking, poses (rule classifier), pinch distances 5th/50th/95th ==")
    rows: list[tuple[object, ...]] = []
    for name in cap.segment_names:
        m = cap.mask(name)
        idx = [i for i in np.flatnonzero(m) if hands[i] is not None]
        labels = cap.handedness[m & found]
        dominant = float(np.mean(labels == str(s.dominant_hand))) if len(labels) else 0.0
        poses = Counter(classifier.classify(hands[i], feats[i]).value for i in idx)  # type: ignore[arg-type]
        top = ", ".join(f"{p} {n / max(len(idx), 1):.0%}" for p, n in poses.most_common(3))
        pi = np.array([feats[i].pinch_index for i in idx])  # type: ignore[union-attr]
        pm = np.array([feats[i].pinch_middle for i in idx])  # type: ignore[union-attr]
        r = replay_phase(cap, s, hands, name)
        clicks = f"{r.left}/{r.right}" if r else "-"
        slept = (f"{r.sleeps} (first at {r.first_sleep_s:.1f} s)" if r.sleeps else "0") if r else "-"
        rows.append(
            (name, f"{found[m].mean():.0%}", f"{dominant:.0%}", top, percentiles(pi), percentiles(pm), clicks, slept)
        )
    headers = ("phase", "found", s.dominant_hand.value, "poses", "thumb-index", "thumb-middle", "clicks L/R", "sleeps")
    print(table(headers, rows))
    print("Clicks and sleeps: each phase replayed on its own, starting with mouse control awake.\n")


def mouse_report(cap: Capture) -> None:  # noqa: PLR0915 - a linear report, clearer in one place
    s = defaults_for(cap)
    fw, fh = cap.meta["frame_size"]
    sw, sh = cap.meta["screen_size"]
    r_left, r_top, r_right, r_bottom = view_region(s)
    gain = np.array([sw / ((r_right - r_left) * fw), sh / ((r_bottom - r_top) * fh)])
    found = cap.found()
    hands = cap.hands()
    feats = [hand_features(h) if h else None for h in hands]
    seconds = (cap.t_ms[-1] - cap.t_ms[0]) / 1000
    print(
        f"Capture: {len(cap.t_ms)} frames in {seconds:.0f} s ({len(cap.t_ms) / seconds:.1f} fps), "
        f"camera {fw}x{fh}, screen {sw}x{sh}, cursor gain {gain[0]:.1f} x {gain[1]:.1f} screen px per camera px"
    )
    print(f"Replays use the current defaults with the recorded hand: {s}\n")

    print("== Tracking per phase ==")
    rows: list[tuple[object, ...]] = []
    for name in cap.segment_names:
        m = cap.mask(name)
        labels = cap.handedness[m & found]
        dominant = float(np.mean(labels == str(s.dominant_hand))) if len(labels) else 0.0
        rows.append((name, int(m.sum()), f"{found[m].mean():.0%}", f"{dominant:.0%}", float(np.nanmean(cap.score[m]))))
    print(table(("phase", "frames", "hand found", f"labelled {s.dominant_hand}", "score"), rows), "\n")

    print("== Landmark jitter while holding still (RMS, camera px -> screen px) ==")
    rows.clear()
    for name in STILL_PHASES:
        m = cap.mask(name) & found
        for lm in (Landmark.INDEX_TIP, Landmark.INDEX_MCP, Landmark.WRIST):
            px = jitter(cap.image[m][:, lm, :2] * (fw, fh))
            rows.append((name, lm.name, px, px * float(gain.mean())))
    print(table(("phase", "landmark", "camera px", "screen px"), rows), "\n")

    print("== Pinch distances (palm lengths): 5th / 50th / 95th percentile ==")
    rows.clear()
    for name in cap.segment_names:
        m = cap.mask(name)
        pi = np.array([f.pinch_index for f, ok in zip(feats, m, strict=True) if ok and f])
        pm = np.array([f.pinch_middle for f, ok in zip(feats, m, strict=True) if ok and f])
        rows.append((name, percentiles(pi), percentiles(pm)))
    print(table(("phase", "thumb-index", "thumb-middle"), rows), "\n")

    current = replay(cap, s, hands)
    print(
        f"== Replay with current settings (pinch_on {s.pinch_on}, pinch_off {s.pinch_off}, "
        f"filter {s.smoothing_min_cutoff}/{s.smoothing_beta}) =="
    )
    rows.clear()
    for name in cap.segment_names:
        m = cap.mask(name)
        armed = np.mean([st is ControlState.MOUSE for st, ok in zip(current.states, m, strict=True) if ok])
        frames = [int(i) for i in np.flatnonzero(m) if int(i) in current.cursor]
        pts = np.array([current.cursor[i] for i in frames]) * (sw, sh) if frames else np.empty((0, 2))
        cursor_jitter = jitter(pts) if len(pts) > SMOOTH_WINDOW else float("nan")
        rows.append(
            (
                name,
                f"{armed:.0%}",
                presses_in(current, m, MouseButton.LEFT),
                presses_in(current, m, MouseButton.RIGHT),
                cursor_jitter,
            )
        )
    print(table(("phase", "armed", "left presses", "right presses", "cursor jitter px"), rows))
    print(
        "Expected: no presses in open_palm/point_still/point_move/natural; ~1 left press per second in "
        "pinch_index, ~1 right press per second in pinch_middle.\n"
    )

    print("== Pinch thresholds (replayed through the controller) ==")
    print("Wanted: left presses in pinch_index, right presses in pinch_middle. Wrong: the other button there.")
    print("Drift: median distance (screen px) between the cursor when the hand was last open and the click.\n")
    rows.clear()
    for on in (0.18, 0.20, 0.22, 0.25):
        for gap in (0.08, 0.12):
            for rollback in (0.0, 0.2, 0.3, 0.45):
                trial = dataclasses.replace(s, pinch_on=on, pinch_off=on + gap, click_rollback_s=rollback)
                r = replay(cap, trial, hands)
                left, right = cap.mask("pinch_index"), cap.mask("pinch_middle")
                unwanted = [
                    presses_in(r, cap.mask(n), MouseButton.LEFT) + presses_in(r, cap.mask(n), MouseButton.RIGHT)
                    for n in NO_CLICK_PHASES
                ]
                wrong = presses_in(r, left, MouseButton.RIGHT) + presses_in(r, right, MouseButton.LEFT)
                rows.append(
                    (
                        on,
                        on + gap,
                        rollback,
                        presses_in(r, left, MouseButton.LEFT),
                        presses_in(r, right, MouseButton.RIGHT),
                        wrong,
                        *unwanted,
                        click_drift(r, feats, sw, sh),
                    )
                )
    print(table(("on", "off", "rollback", "L wanted", "R wanted", "wrong", *NO_CLICK_PHASES, "drift px"), rows))
    print()

    print("== Cursor filter: shaking while still vs error while moving (screen px RMS, lower is better) ==")
    still = cap.mask("point_still") & found
    moving = cap.mask("point_move") & found
    raw = {}
    for name, m in (("still", still), ("moving", moving)):
        idx = np.flatnonzero(m)
        region = view_region(s)
        points = [knuckle_centre(h) for h in (hands[i] for i in idx) if h is not None]
        raw[name] = (idx, np.array([map_to_region(x if cap.mirrored else 1 - x, y, region) for x, y in points]))
    rows.clear()
    for min_cutoff in (0.3, 0.5, 1.0, 2.0):
        for beta in (0.5, 2.0, 5.0, 10.0):
            errors = []
            for name in ("still", "moving"):
                idx, target = raw[name]
                fx, fy = OneEuroFilter(min_cutoff, beta), OneEuroFilter(min_cutoff, beta)
                t = cap.t_ms[idx] / 1000
                out = np.array([(fx(x, ti), fy(y, ti)) for (x, y), ti in zip(target, t, strict=True)]) * (sw, sh)
                # Still: the cursor's own shaking. Moving: distance to where the hand really was (lag + shaking).
                errors.append(jitter(out) if name == "still" else rms(out - centered_mean(target) * (sw, sh)))
            rows.append((min_cutoff, beta, *errors))
    print(table(("min_cutoff", "beta", "still px", "moving px"), rows))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path, nargs="?")
    args = parser.parse_args()
    report(load(args.path or latest_capture()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
