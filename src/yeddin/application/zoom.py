"""Zoom with both hands: thumb and index of each touch, and the page grows as the hands move apart, as it does under two
fingers on a phone.

The mouse hand's pinch also clicks, and a click can't be taken back. What makes it a zoom instead:
- Both pinches begin within ``_TOGETHER_S`` of each other. A hand that holds a pen or a cup looks pinched too, but for
  minutes, and the clicks beside it have to stay clicks.
- Nobody closes both hands in the same picture. If the other hand came first, the mouse hand's pinch is a zoom at once.
  If the mouse hand came first and the other one is about to close, the click waits, for ``_WAIT_S`` at most. No click
  ever waits while only one hand is there.
"""

from __future__ import annotations

import math
from collections import deque

from yeddin.application.mouse_control import knuckle_centre
from yeddin.application.pinch import PinchDetector
from yeddin.application.speed import PACE_FRAMES, PACE_S, Speed, palm_in_image
from yeddin.core.settings import ControlSettings
from yeddin.domain.filters import OneEuroFilter
from yeddin.domain.geometry import hand_features
from yeddin.domain.gestures import STILL, Pose
from yeddin.domain.hand import Hand, Landmark
from yeddin.domain.ports import PointerOutput, PoseClassifier

_TOGETHER_S, _WAIT_S = 0.5, 0.2
#: About to close: the fingertips are nearer than this, and came nearer by so much within so long (palm lengths). Or
#: the picture already shows them touching.
_NEAR, _COMES, _COMES_S = 0.75, 0.12, 0.35
_LOST_S = 0.3  # a hand unseen for this long isn't there any more
_STILL_S = 0.1  # an open hand or a fist that lasts this long isn't one picture read wrong: it doesn't pinch
#: The hands have to move this much apart or together before anything zooms: they shake (natural logarithm: 5%).
_STARTS = 0.05
#: Twice as far apart is twice as large: five notches of the wheel, as in a browser's steps from 100 to 200%.
_UNITS = 5 * 120 / math.log(2)
_MIN_STEP = 10  # wheel units
_NEAREST = 0.8  # palm lengths; between hands nearer than this, a tremble would be a big change


class _Still:
    """Whether a pose that never pinches has lasted."""

    def __init__(self) -> None:
        self._since: float | None = None

    def lasts(self, now: float, pose: Pose) -> bool:
        if pose not in STILL:
            self._since = None
            return False
        self._since = now if self._since is None else self._since
        return now - self._since >= _STILL_S


class OtherHand:
    """The one that doesn't move the mouse. All that matters of it is whether it pinches."""

    def __init__(self, settings: ControlSettings, classifier: PoseClassifier) -> None:
        self._classifier = classifier
        self._pace = Speed(PACE_S, PACE_FRAMES, firm=True)
        self._still = _Still()
        self._gaps: deque[tuple[float, float]] = deque()
        self._seen_at = -math.inf
        self.pinch = PinchDetector(settings)
        self.closing = False
        self.hand: Hand | None = None  # in this picture

    def update(self, now: float, hand: Hand | None) -> None:
        self.hand = hand
        if hand is None:
            if now - self._seen_at > _LOST_S:
                self.reset()
            return
        self._seen_at = now
        features = hand_features(hand)
        reading = self._classifier.read(hand, features)
        speed = self._pace.update(now, hand, knuckle_centre(hand))
        if self._still.lasts(now, reading.pose):
            self.pinch.reset()
        elif reading.pose not in STILL:
            self.pinch.update(now, features, reading, speed)
        self._gaps.append((now, features.touch_index))
        while now - self._gaps[0][0] > _COMES_S:
            self._gaps.popleft()
        comes = max(gap for _, gap in self._gaps) - features.touch_index >= _COMES
        about = (features.touch_index < _NEAR and comes) or (features.contact or 0.0) >= 0.5
        self.closing = about and not self.pinch.touching

    def reset(self) -> None:
        self.pinch.reset()
        self._pace.clear()
        self._gaps.clear()
        self.closing = False


class Zoom:
    """Not thread-safe: call it from the tracking thread only."""

    def __init__(self, pointer: PointerOutput) -> None:
        self._pointer = pointer
        self._filter = OneEuroFilter(1.5, 4.0)
        self._still = _Still()
        self._ended_at = self._held_at = -math.inf
        self._from: float | None = None  # how far apart the hands were (logarithm), once both were seen
        self._moves = False
        self._left = 0.0  # wheel units not sent yet
        self.active = False

    def waits(self, now: float, pinch: PinchDetector, other: OtherHand) -> bool:
        """Whether a click of the mouse hand had better wait: a zoom begins in this picture, or the other hand is about
        to pinch too."""
        return self._both(now, pinch, other.pinch) or (other.closing and now - pinch.since < _WAIT_S)

    def begins(self, now: float, pinch: PinchDetector, other: OtherHand) -> bool:
        """Whether a zoom begins, or goes on after one of the hands was read wrong. ``pinch`` is the mouse hand's."""
        if self.active or not self._both(now, pinch, other.pinch):
            return False
        self.active, self._held_at = True, now
        self._from, self._moves, self._left = None, False, 0.0
        self._filter.reset()
        return True

    def _both(self, now: float, one: PinchDetector, two: PinchDetector) -> bool:
        """Both touch, since about the same moment, and at least one of them was seen to close."""
        if not (one.touching and two.touching):
            return False
        together = abs(one.since - two.since) <= _TOGETHER_S and (one.held or two.held)
        return together or now - self._ended_at <= _TOGETHER_S

    def lose_hand(self, now: float) -> None:
        """One of the hands isn't seen in this picture."""
        if now - self._held_at > _LOST_S:
            self.end(now)

    def update(self, now: float, hand: Hand, pose: Pose, pinch: PinchDetector, other: OtherHand) -> int:
        """The wheel units zoomed in this picture. ``hand``, ``pose`` and ``pinch`` are the mouse hand's; the zoom ends
        when either lets go."""
        if other.hand is None:
            self.lose_hand(now)
            return 0
        if self._still.lasts(now, pose) or not pinch.touching or not other.pinch.touching:
            self.end(now)
            return 0
        self._held_at = now
        nearest = _NEAREST * palm_in_image(hand)
        apart = self._filter(math.log(max(math.dist(_pinch_point(hand), _pinch_point(other.hand)), nearest)), now)
        if self._from is None:
            self._from = apart
        moved = apart - self._from
        if not self._moves:
            if abs(moved) < _STARTS:
                return 0
            self._moves = True
            moved -= math.copysign(_STARTS, moved)
        self._from = apart
        self._left += moved * _UNITS
        whole = int(self._left)
        if abs(whole) < _MIN_STEP:
            return 0
        self._left -= whole
        self._pointer.zoom(whole)
        return whole

    def end(self, now: float) -> None:
        if self.active:
            self.active, self._ended_at = False, now
            self._pointer.end_zoom()


def _pinch_point(hand: Hand) -> tuple[float, float]:
    """Where thumb and index meet, in image heights."""
    x, y = hand.landmarks[[Landmark.THUMB_TIP, Landmark.INDEX_TIP], :2].mean(axis=0)
    return float(x) * hand.aspect, float(y)
