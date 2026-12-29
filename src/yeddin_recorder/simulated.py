"""A person who isn't there: does what the recorder asks, with a hand made of the shapes that Yeddin draws.

For the tests and the self-test. Its time runs as fast as the computer can: a whole session takes seconds.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from itertools import count

import numpy as np

from yeddin.application.engine import IDLE_AFTER_MS, IDLE_EVERY, FrameResult
from yeddin.core.settings import Settings
from yeddin.domain.hand import Hand, Handedness, TrackingResult
from yeddin.domain.ports import FrameSourceError, ImageArray
from yeddin.ui.items import hand_shapes
from yeddin_recorder.guide import LOWER, WAYS, View

STEP_MS = 33
_PALM = 0.17  # of the picture's height
_THINKS_MS = 900  # before it does what it reads
_LEAVES_MS = 400
_FLICKS_EVERY_MS, _FLICK_MS, _BACK_MS = 1300, 160, 420


def make_hand(pose: str, x: float, y: float, side: Handedness, aspect: float) -> Hand:
    """With its wrist at ``x``, ``y`` in the mirrored picture."""
    shape = hand_shapes()[pose].copy()
    if side is Handedness.LEFT:
        shape[:, 0] *= -1
    landmarks = shape * np.array((_PALM / aspect, _PALM, _PALM / aspect), np.float32)
    landmarks[:, :2] += np.array((x, y), np.float32)
    return Hand(landmarks, shape * 0.09, side, 0.97, aspect, touch=0.0)


class Person:
    """Stands in for the camera and Yeddin's tracking (``worker.Engine``)."""

    def __init__(self, size: tuple[int, int] = (640, 480)) -> None:
        self.asked: Callable[[], View | None] = lambda: None
        self.answer: Callable[[], None] = lambda: None  # what it does when it is asked whether to do a step again
        self.stops_when: Callable[[View], bool] | None = None  # there the person and its time stand still
        self.stopped = threading.Event()
        self.hidden = False  # raises the hand, and nobody sees it
        self.other_hand = False
        self.dark = False
        self.unplugged = False
        self.still = False  # holds the hand up and doesn't flick
        self.both_hands = False
        self.opened = self.closed = 0
        self._side = Handedness.RIGHT
        self._size = size
        self._now = 1000
        self._doing, self._since, self._hand_at = "", 0, 0
        self._asked_at: int | None = None
        self._did: View | None = None
        self._count = count()
        self._picture = self._room()

    def __call__(self, settings: Settings) -> Person:
        self._side = settings.control.dominant_hand
        return self

    @property
    def source_description(self) -> str:
        return f"Simulated camera · {self._size[0]}×{self._size[1]} · 30 fps"

    def start(self) -> None:
        self.opened += 1

    def close(self) -> None:
        self.closed += 1

    def step(self) -> FrameResult | None:
        if self.unplugged:
            raise FrameSourceError("The camera stopped sending pictures.")
        if self._stands_still():
            time.sleep(0.02)
            self._now += 1
        else:
            self._now += STEP_MS
        hand = self._hand()
        waiting = self._now - self._hand_at > IDLE_AFTER_MS and next(self._count) % IDLE_EVERY  # as Yeddin does
        hands = () if hand is None or waiting else (hand,)
        if hands:
            self._hand_at = self._now
        tracking = TrackingResult(self._now, hands, 0.0 if waiting else 8.0)
        return FrameResult(self._picture, tracking, 30.0, 8.0, self.dark)

    def _stands_still(self) -> bool:
        view = self.asked()
        if view is not None and self.stops_when is not None and self.stops_when(view):
            self.stopped.set()
        return self.stopped.is_set()

    def go_on(self) -> None:
        self.stops_when = None
        self.stopped.clear()

    def _hand(self) -> Hand | None:
        asked = self.asked()
        if asked is not None and asked.asking:
            asked = self._finishes()
        else:
            self._asked_at, self._did = None, asked
        if asked is None or self.hidden:
            return None
        doing = f"{asked.name} {asked.words}"
        if doing != self._doing:
            self._doing, self._since = doing, self._now
        since = self._now - self._since
        if asked.words == LOWER or asked.name.startswith("natural"):
            return None
        if since < _THINKS_MS:
            return None if asked.pose == "open_palm" else self._at(asked.pose, 0.0, 0.0)
        dx = dy = 0.0
        if asked.motion in WAYS and not self.still:
            into = (since - _THINKS_MS) % _FLICKS_EVERY_MS
            far = min(into / _FLICK_MS, 1.0) if into < _FLICK_MS * 1.5 else max(0.0, 1 - (into - 240) / _BACK_MS)
            dx, dy = (1.2 * far * _PALM * way for way in WAYS[asked.motion])
        return self._at(asked.pose, dx, dy)

    def _finishes(self) -> View | None:
        """The step is over: it goes on for a moment, and then that hand goes to the mouse."""
        if self._asked_at is None:
            self._asked_at = self._now
        if self.stopped.is_set() or self._now - self._asked_at < _LEAVES_MS:
            return self._did
        self.answer()
        return None

    def _at(self, pose: str, dx: float, dy: float) -> Hand:
        aspect = self._size[0] / self._size[1]
        right = (self._side is Handedness.RIGHT) != self.other_hand
        side = Handedness.RIGHT if right else Handedness.LEFT
        return make_hand(pose, (0.72 if right else 0.28) + dx / aspect, 0.72 + dy, side, aspect)

    def _room(self) -> ImageArray:
        width, height = self._size
        yy, xx = np.mgrid[0:height, 0:width]
        light = 150 * np.exp(-(((xx - width * 0.8) / width) ** 2 + ((yy - height * 0.1) / height) ** 2) * 3)
        shade = np.stack([34 + 0.72 * light, 38 + 0.66 * light, 48 + 0.55 * light], axis=-1)
        return np.ascontiguousarray(shade.astype(np.uint8))
