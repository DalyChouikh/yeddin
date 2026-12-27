"""The per-frame tracking loop: frame source -> pre-processing -> hand tracker -> result.

Framework-free: it only talks to the domain ports, so the same engine drives the GUI, the headless benchmark and
the unit tests (with fake sources and trackers).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from types import TracebackType

import numpy as np

from yeddin.application.light import LightWatch
from yeddin.core.metrics import Ema, RateMeter
from yeddin.domain.hand import Handedness, TrackingResult
from yeddin.domain.ports import FrameSource, FrameSourceError, HandTracker, ImageArray

#: Consecutive empty reads tolerated before the source is considered lost (~1 s at 30 fps).
MAX_CONSECUTIVE_MISSES = 30
#: Looking for a hand is nearly all of the work (8.6 ms of processor time per picture, everything else 1 ms, measured
#: 2026-12-25), and most of the day there is none. After this long without one, only every third picture is searched: a
#: hand is then noticed at most 0.07 s later, and from there on every picture counts again.
IDLE_AFTER_MS, IDLE_EVERY = 2000, 3


@dataclass(frozen=True, slots=True, eq=False)
class FrameResult:
    frame_rgb: ImageArray  # what the tracker saw (mirrored if enabled), (H, W, 3) uint8 RGB
    tracking: TrackingResult
    fps: float  # smoothed end-to-end frames per second
    inference_ms: float  # smoothed tracker latency
    needs_light: bool = False


def to_rgb(frame_bgr: ImageArray, *, mirror: bool) -> ImageArray:
    """BGR -> RGB, optionally mirrored, in a single contiguous copy (no OpenCV needed)."""
    view = frame_bgr[:, ::-1, ::-1] if mirror else frame_bgr[:, :, ::-1]
    return np.ascontiguousarray(view)


def zoomed(frame: ImageArray, zoom: float) -> ImageArray:
    """The middle of the frame, ``zoom`` times closer: 2 keeps half of the width and half of the height."""
    if zoom <= 1.0:
        return frame
    height, width = frame.shape[:2]
    h, w = round(height / zoom), round(width / zoom)
    top, left = (height - h) // 2, (width - w) // 2
    return frame[top : top + h, left : left + w]


class TrackingEngine:
    """Owns a frame source and a tracker. Not thread-safe: create, step and close it from one thread."""

    def __init__(
        self,
        source: FrameSource,
        tracker: HandTracker,
        *,
        mirror: bool = True,
        zoom: float = 1.0,
        mouse_hand: Handedness = Handedness.RIGHT,
        # perf_counter, not monotonic: before Python 3.13, monotonic moves in steps of 15.6 ms on Windows, half a
        # camera frame, which reads as the hand speeding up and slowing down on every frame.
        clock_ms: Callable[[], int] = lambda: time.perf_counter_ns() // 1_000_000,
    ) -> None:
        self._source = source
        self._tracker = tracker
        self._mirror = mirror
        self._zoom = zoom
        self.mouse_hand = mouse_hand
        self.both_hands = False  # whether the other one matters too
        self._clock_ms = clock_ms
        self._rate = RateMeter(alpha=0.1)
        self._latency = Ema(alpha=0.1)
        self._light = LightWatch()
        self._misses = 0
        self._hand_at: int | None = None  # when one was last seen, or when it began to look
        self._unsearched = 0

    @property
    def source_description(self) -> str:
        return self._source.description

    def start(self) -> None:
        self._source.open()

    def step(self) -> FrameResult | None:
        """Process the next frame. Returns ``None`` when the source had no frame this time.

        Raises ``FrameSourceError`` when the source stays silent for too long (e.g. camera unplugged).
        """
        asked = time.perf_counter()
        frame = self._source.read()
        waited_ms = (time.perf_counter() - asked) * 1000.0
        if frame is None:
            self._misses += 1
            if self._misses >= MAX_CONSECUTIVE_MISSES:
                raise FrameSourceError(f"{self._source.description} stopped sending frames")
            return None
        self._misses = 0

        rgb = to_rgb(zoomed(frame, self._zoom), mirror=self._mirror)
        timestamp = self._clock_ms()
        dim = self._light.update(timestamp, rgb, waited_ms=waited_ms, offers=self._source.rate)
        if self._skips(timestamp):
            nothing = TrackingResult(timestamp_ms=timestamp, hands=(), inference_ms=0.0)
            return FrameResult(rgb, nothing, self._rate.tick(), self._latency.value, dim)
        started = time.perf_counter()
        hands = self._tracker.detect(rgb, timestamp, self.mouse_hand, both=self.both_hands)
        inference_ms = (time.perf_counter() - started) * 1000.0
        if hands:
            self._hand_at = timestamp

        return FrameResult(
            frame_rgb=rgb,
            tracking=TrackingResult(timestamp_ms=timestamp, hands=hands, inference_ms=inference_ms),
            fps=self._rate.tick(),
            inference_ms=self._latency.update(inference_ms),
            needs_light=dim,
        )

    def _skips(self, now: int) -> bool:
        if self._hand_at is None:
            self._hand_at = now
        if now - self._hand_at < IDLE_AFTER_MS or self._unsearched == IDLE_EVERY - 1:
            self._unsearched = 0
            return False
        self._unsearched += 1
        return True

    def close(self) -> None:
        try:
            self._source.close()
        finally:
            self._tracker.close()

    def __enter__(self) -> TrackingEngine:
        self.start()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()
