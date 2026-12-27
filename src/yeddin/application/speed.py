"""How fast a hand moves."""

from __future__ import annotations

import math
from collections import deque
from itertools import pairwise

from yeddin.application.mouse_control import Point
from yeddin.domain.hand import Hand, Landmark

#: How fast a hand goes right now: over this long, and only known with this many frames.
PACE_S, PACE_FRAMES = 0.12, 2
#: Nor is a ``firm`` speed known while the palm's length in the picture jumps: MediaPipe has then put the hand's points
#: on a sleeve or a wall. From one picture to the next it changed by 6% at most in 130 recorded pinches, by 11 to 29% in
#: most clicks of people whose hand wasn't there. So 5% are allowed, and 1.2 times its length in a second.
_SLIP, _SLIP_PER_S = 0.05, 1.2


def palm_in_image(hand: Hand) -> float:
    """The palm's length in the image (image heights): wrist to middle knuckle."""
    wrist, knuckle = hand.landmarks[Landmark.WRIST], hand.landmarks[Landmark.MIDDLE_MCP]
    return max(math.hypot(float(knuckle[0] - wrist[0]) * hand.aspect, float(knuckle[1] - wrist[1])), 1e-3)


class Speed:
    """How fast the hand moves: knuckle centre over the last ``window_s``, in palm lengths per second
    (wrist to middle knuckle in the image), so it doesn't depend on the distance to the camera. ``firm``: it is only
    known while the points sit firmly on the hand."""

    def __init__(self, window_s: float, min_frames: int, *, firm: bool = False) -> None:
        self._points: deque[tuple[float, float, float, float]] = deque()
        self._window_s, self._frames, self._firm = window_s, min_frames, firm
        self.now = math.inf

    def clear(self) -> None:
        self._points.clear()
        self.now = math.inf

    def update(self, now: float, hand: Hand, anchor: Point) -> float:
        self._points.append((now, anchor[0] * hand.aspect, anchor[1], palm := palm_in_image(hand)))
        while len(self._points) > 2 and now - self._points[0][0] > self._window_s:
            self._points.popleft()  # a slow camera may have no two frames within the window
        (t0, x0, y0, _), (t1, x1, y1, _) = self._points[0], self._points[-1]
        known = len(self._points) >= self._frames and not (self._firm and self._slips())
        self.now = math.hypot(x1 - x0, y1 - y0) / palm / max(self._window_s, t1 - t0) if known else math.inf
        return self.now

    def _slips(self) -> bool:
        return any(abs(math.log(b[3] / a[3])) > _SLIP + _SLIP_PER_S * (b[0] - a[0]) for a, b in pairwise(self._points))
