"""Runs a guided recording session: shows each instruction over the webcam and records landmarks per segment.

The session is self-paced so that every segment really contains what its label says:
- a step can wait for the user (``Gate.KEY``: press Space) or for a visible, still hand (``Gate.STILL``) first;
  a ``Gate.STILL`` step is also redone automatically when the hand moves or is lost during it;
- countdown steps show 3-2-1 before recording starts;
- R redoes the current segment (its frames so far are dropped), Esc stops and keeps finished segments;
- a red warning shows whenever the hand is not visible during a segment.
"""

from __future__ import annotations

import ctypes
import dataclasses
import math
import sys
import time
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from _overlay import draw_banner, draw_cue, draw_hands, draw_region, draw_warning

from yeddin.application.engine import FrameResult, TrackingEngine
from yeddin.application.mouse_control import region_in_image
from yeddin.bootstrap import build_engine
from yeddin.core.paths import settings_file
from yeddin.core.settings import Settings
from yeddin.domain.geometry import knuckle_centre
from yeddin.domain.hand import Hand, Handedness
from yeddin.domain.ports import FrameSourceError
from yeddin.infrastructure.recordings import NO_SEGMENT, Recording, RecordingWriter, Segment, summarize

WINDOW = "Yeddin recording"
KEYS_HELP = "Space start | R redo | Esc stop"
ESC, SPACE = 27, 32
REDO_KEYS = (ord("r"), ord("R"))
REDO_COUNTDOWN_S = 3.0
STILL_FOR_S = 0.5  # Gate.STILL: the hand must be visible and still this long
STILL_TRAVEL = 0.03  # ... moving less than this (fraction of the image)
#: A Gate.STILL step is redone when the hand moves more than this during it. Measured on the first self-paced
#: session: truly still 1 s idle segments moved 0.011 and 0.029; the others held the return from the last swipe.
STILL_STEP_TRAVEL = 0.05


class Gate(StrEnum):
    NONE = "none"
    KEY = "key"  # wait until the user presses Space
    STILL = "still"  # wait until the hand is visible and still


@dataclass(frozen=True, slots=True)
class Step:
    segment: int  # index into the segments, or NO_SEGMENT for a pause
    seconds: float
    text: str  # banner text
    cue: str = ""  # large text in the middle of the image
    direction: tuple[float, float] | None = None  # arrow drawn with the cue
    gate: Gate = Gate.NONE
    countdown: bool = False  # show the seconds left as the cue


class Outcome(Enum):
    DONE = "done"
    REDO = "redo"  # the user asked to redo the step
    MOVED = "moved"  # a Gate.STILL step was not still
    STOP = "stop"


def duration(steps: Sequence[Step]) -> float:
    """Recording time without the user's own pauses (gates)."""
    return sum(s.seconds for s in steps)


def screen_size() -> tuple[int, int]:
    if sys.platform != "win32":
        return 0, 0
    metrics = ctypes.windll.user32.GetSystemMetrics
    return int(metrics(78)), int(metrics(79))  # SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN


def load_settings(hand: Handedness | None = None) -> Settings:
    """The user's settings, with ``hand`` if given. Without the automatic zoom: recordings are in the coordinates of one
    picture."""
    settings = Settings.load(settings_file())
    settings = dataclasses.replace(settings, camera=dataclasses.replace(settings.camera, auto_zoom=False))
    if hand is not None:
        settings = dataclasses.replace(settings, control=dataclasses.replace(settings.control, dominant_hand=hand))
    return settings


class _Session:
    def __init__(self, engine: TrackingEngine, writer: RecordingWriter, settings: Settings, steps: Sequence[Step]):
        self._engine = engine
        self._writer = writer
        self._steps = steps
        self._region = region_in_image(settings.control, mirrored=settings.camera.mirror)
        self._recent: deque[tuple[float, tuple[float, float] | None]] = deque()
        self.frame_size = (settings.camera.width, settings.camera.height)
        self.completed = 0

    def run(self) -> bool:
        """Returns False when the user stopped early."""
        for n, step in enumerate(self._steps, start=1):
            if self._attempt(step, n) is Outcome.STOP:
                if step.segment != NO_SEGMENT:
                    self._writer.discard_segment(step.segment)
                return False
            self.completed += step.segment != NO_SEGMENT
        return True

    def _attempt(self, step: Step, n: int) -> Outcome:
        """Gate then record the step, again and again while it must be redone. Returns DONE or STOP."""
        if not self._gate(step, n):
            return Outcome.STOP
        while (outcome := self._timed(step, n)) not in (Outcome.DONE, Outcome.STOP):
            self._writer.discard_segment(step.segment)
            if outcome is Outcome.MOVED:
                again = self._gate(step, n, note="You moved: hold still until the cue")
            else:
                countdown = Step(NO_SEGMENT, REDO_COUNTDOWN_S, f"Again: {step.text}", countdown=True)
                again = self._timed(countdown, n) is not Outcome.STOP
            if not again:
                return Outcome.STOP
        return outcome

    # ------------------------------------------------------------------------------------------ phases
    def _gate(self, step: Step, n: int, note: str | None = None) -> bool:
        if step.gate is Gate.NONE:
            return True
        cue = "press SPACE" if step.gate is Gate.KEY else "hold still"
        while True:
            result, hand = self._next(NO_SEGMENT)
            key = self._show(result, step, n, 0.0, cue=cue, warning=note if hand else "Hand not visible")
            if key == ESC:
                return False
            if (step.gate is Gate.KEY and key == SPACE) or (step.gate is Gate.STILL and self._still()):
                return True

    def _timed(self, step: Step, n: int) -> Outcome:
        started = time.monotonic()
        points: list[tuple[float, float] | None] = []
        while (elapsed := time.monotonic() - started) < step.seconds:
            result, hand = self._next(step.segment)
            points.append(knuckle_centre(hand) if hand else None)
            cue = str(math.ceil(step.seconds - elapsed)) if step.countdown else step.cue
            warning = "Hand not visible" if hand is None and step.segment != NO_SEGMENT else None
            key = self._show(result, step, n, elapsed / step.seconds, cue=cue, warning=warning)
            if key == ESC:
                return Outcome.STOP
            if key in REDO_KEYS and step.segment != NO_SEGMENT:
                return Outcome.REDO
        if step.gate is Gate.STILL and not _still(points, STILL_STEP_TRAVEL):
            return Outcome.MOVED
        return Outcome.DONE

    # ----------------------------------------------------------------------------------------- helpers
    def _next(self, segment: int) -> tuple[FrameResult, Hand | None]:
        while (result := self._engine.step()) is None:
            pass
        hand = self._writer.add(result.tracking, segment)
        now = result.tracking.timestamp_ms / 1000
        self._recent.append((now, knuckle_centre(hand) if hand else None))
        while self._recent and now - self._recent[0][0] > STILL_FOR_S:
            self._recent.popleft()
        return result, hand

    def _still(self) -> bool:
        return _still([p for _, p in self._recent], STILL_TRAVEL)

    def _show(self, result: FrameResult, step: Step, n: int, progress: float, *, cue: str, warning: str | None) -> int:
        frame = cv2.cvtColor(result.frame_rgb, cv2.COLOR_RGB2BGR)
        self.frame_size = (frame.shape[1], frame.shape[0])
        draw_region(frame, self._region)
        draw_hands(frame, result.tracking.hands)
        draw_banner(frame, step.text, progress, f"step {n}/{len(self._steps)} | {KEYS_HELP}")
        if cue:
            draw_cue(frame, cue, step.direction if cue == step.cue else None)
        if warning:
            draw_warning(frame, warning)
        cv2.imshow(WINDOW, frame)
        return cv2.waitKey(1) & 0xFF


def _still(points: Sequence[tuple[float, float] | None], travel: float) -> bool:
    """The hand was visible in every frame (at least 5) and its knuckle centre moved less than ``travel``."""
    if len(points) < 5 or any(p is None for p in points):
        return False
    span = np.ptp(np.array(points, dtype=float), axis=0)
    return bool(span.max() < travel)


def run_guided(
    steps: Sequence[Step],
    segments: Sequence[Segment],
    out: Path,
    extra_meta: Mapping[str, Any] | None = None,
    hand: Handedness | None = None,
) -> int:
    """Record ``steps``; Esc stops early and keeps the segments already finished. Returns a process exit code."""
    settings = load_settings(hand)
    writer = RecordingWriter(segments, settings.control.dominant_hand)
    try:
        with build_engine(settings) as engine:
            session = _Session(engine, writer, settings, steps)
            complete = session.run()
    except FrameSourceError as exc:
        print(f"Camera problem: {exc}. Close Yeddin or any other app using the camera, then try again.")
        return 2
    finally:
        cv2.destroyAllWindows()

    if session.completed == 0:
        print("Stopped before any segment was finished; nothing saved.")
        return 1
    meta = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "complete": complete,
        "frame_size": session.frame_size,
        "screen_size": screen_size(),
        "settings": dataclasses.asdict(settings),
        **(extra_meta or {}),
    }
    writer.save(out, meta)
    note = "" if complete else " (stopped early, finished segments kept)"
    print(f"Saved {writer.frames} frames to {out}{note}")
    print_summary(Recording.load(out))
    return 0 if complete else 1


def print_summary(recording: Recording) -> None:
    print(f"\n{'label':>14}  {'frames':>6}  hand found")
    for label, frames, found in summarize(recording):
        warning = "   <- hand often lost, consider recording again" if found < 0.8 else ""
        print(f"{label:>14}  {frames:>6}  {found:>9.0%}{warning}")
