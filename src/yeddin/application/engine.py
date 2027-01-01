"""The per-frame tracking loop: frame source -> pre-processing -> hand tracker -> result.

Framework-free: it only talks to the domain ports, so the same engine drives the GUI, the headless benchmark and
the unit tests (with fake sources and trackers).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from types import TracebackType

import numpy as np

from yeddin.application.detail import Detail
from yeddin.application.framing import WHOLE, Framing, Still, View
from yeddin.application.light import LightWatch
from yeddin.core.metrics import Ema, RateMeter
from yeddin.domain.hand import Hand, Handedness, TrackingResult
from yeddin.domain.ports import FrameSource, FrameSourceError, HandTracker, ImageArray

log = logging.getLogger(__name__)

#: Consecutive empty reads tolerated before the source is considered lost (~1 s at 30 fps).
MAX_CONSECUTIVE_MISSES = 30
#: Looking for a hand is nearly all of the work (8.6 ms of processor time per picture, everything else 1 ms, measured
#: 2026-12-25), and most of the day there is none. After this long without one, only every third picture is searched: a
#: hand is then noticed at most 0.07 s later, and from there on every picture counts again.
IDLE_AFTER_MS = 2000
#: The log says how close the view is when it has changed by this much, and not more often than this.
_TELLS, _TELLS_MS = 1.25, 5000


@dataclass(frozen=True, slots=True, eq=False)
class FrameResult:
    frame_rgb: ImageArray  # what the preview shows (mirrored if enabled), (H, W, 3) uint8 RGB
    tracking: TrackingResult
    fps: float  # smoothed end-to-end frames per second
    inference_ms: float  # smoothed tracker latency
    needs_light: bool = False
    brightness: float = 255.0  # of the last few seconds, 0 to 255
    #: Which part of ``frame_rgb`` the tracker saw: the hands' points are fractions of that.
    searched: View = WHOLE


def to_rgb(frame_bgr: ImageArray, *, mirror: bool) -> ImageArray:
    """BGR -> RGB, optionally mirrored, in a single contiguous copy (no OpenCV needed)."""
    view = frame_bgr[:, ::-1, ::-1] if mirror else frame_bgr[:, :, ::-1]
    return np.ascontiguousarray(view)


class TrackingEngine:
    """Owns a frame source and a tracker. Not thread-safe: create, step and close it from one thread."""

    def __init__(
        self,
        source: FrameSource,
        tracker: HandTracker,
        *,
        mirror: bool = True,
        framing: Framing | Still | None = None,
        detail: Detail | None = None,
        mouse_hand: Handedness = Handedness.RIGHT,
        # perf_counter, not monotonic: before Python 3.13, monotonic moves in steps of 15.6 ms on Windows, half a
        # camera frame, which reads as the hand speeding up and slowing down on every frame.
        clock_ms: Callable[[], int] = lambda: time.perf_counter_ns() // 1_000_000,
    ) -> None:
        self._source = source
        self._tracker = tracker
        self._mirror = mirror
        self._framing = framing or Still()
        self._detail = detail
        self.mouse_hand = mouse_hand
        self.both_hands = False  # whether the other one matters too
        self.awake = False  # whether a hand must not be disturbed: it is used, or is waking Yeddin
        self._clock_ms = clock_ms
        self._rate = RateMeter(alpha=0.1)
        self._latency = Ema(alpha=0.1)
        self._light = LightWatch()
        self._misses = 0
        self._hand_at: int | None = None  # when one was last seen, or when it began to look
        self._told = (1.0, -_TELLS_MS)  # how close the view was, and when

    @property
    def source_description(self) -> str:
        return self._source.description

    @property
    def far_aspect(self) -> float:
        """Above 0 once Yeddin was used from far away: see ``CameraSettings``."""
        return self._framing.aspect if self._detail is not None and self._detail.from_afar else 0.0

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
                raise FrameSourceError("The camera stopped sending pictures.")
            return None
        self._misses = 0

        now = self._clock_ms()
        if self._hand_at is None:
            self._hand_at = now
        view = self._framing.look(now, frame, idle=now - self._hand_at >= IDLE_AFTER_MS, awake=self.awake)
        hands: tuple[Hand, ...] = ()
        inference_ms = 0.0
        seen = None
        if view is not None:
            seen = to_rgb(view.cut(frame), mirror=self._mirror)
            started = time.perf_counter()
            hands = self._tracker.detect(seen, now, self.mouse_hand, both=self.both_hands)
            hands = self._placed(hands, frame, view)
            inference_ms = (time.perf_counter() - started) * 1000.0
            self._latency.update(inference_ms)
            self._framing.saw(now, view, hands, self.mouse_hand, awake=self.awake)
        if hands:
            self._hand_at = now

        closeness, (told, told_at) = self._framing.closeness, self._told
        if max(closeness / told, told / closeness) > _TELLS and now - told_at >= _TELLS_MS:
            self._told = closeness, now
            log.info("Zoom: %.1f", closeness)
        shown = self._framing.show(now)
        picture = seen if seen is not None and shown == view else to_rgb(shown.cut(frame), mirror=self._mirror)
        searched = WHOLE if view is None or shown == view else view.within(shown)
        if self._detail is not None:
            self._detail.update(now, closeness, alone_ms=now - self._hand_at, awake=self.awake)
        return FrameResult(
            frame_rgb=picture,
            tracking=TrackingResult(timestamp_ms=now, hands=hands, inference_ms=inference_ms),
            fps=self._rate.tick(),
            inference_ms=self._latency.value,
            needs_light=self._light.update(now, picture, waited_ms=waited_ms, offers=self._source.rate),
            brightness=self._light.brightness,
            searched=searched.flipped() if self._mirror else searched,
        )

    def _placed(self, hands: tuple[Hand, ...], frame: ImageArray, view: View) -> tuple[Hand, ...]:
        """In fractions of ``view``. The tracker saw whole pixels of it, and only what is in the picture."""
        seen = view.cut_of(frame)
        if seen == view or not hands:
            return hands
        aspect = view.width * frame.shape[1] / (view.height * frame.shape[0])
        part = (seen.flipped() if self._mirror else seen).within(view.flipped() if self._mirror else view)
        size = np.array((part.width, part.height, part.width), np.float32)
        place = np.array((part.left, part.top, 0.0), np.float32)
        return tuple(replace(hand, landmarks=hand.landmarks * size + place, aspect=aspect) for hand in hands)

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
