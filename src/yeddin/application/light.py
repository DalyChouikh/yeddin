"""Whether the camera needs more light.

Two signs, both measured (docs/DIFFICULTIES.md, 2026-12-27):

- **The picture is dark.** On public clips darkened step by step, a hand is found in 90% of the pictures in good light,
  in 64% at a mean brightness of 32 and in 47% at 23. Of 50 people's rooms only one is below ``_DARK``, and it is dark.
- **The camera is slow.** In dim light many webcams take fewer pictures, to let in more light for each, and fast
  gestures get lost between them. It counts only where the camera offers more and Yeddin is waiting for it: a busy
  computer isn't helped by a lamp.
"""

from __future__ import annotations

import math

import numpy as np

from yeddin.domain.ports import ImageArray

_SETTLES_MS, _LOOKS_MS = 1000, 3000  # a camera just switched on gets used to the light first
_DARK = 35.0  # mean brightness, 0..255
_SLOW_MS, _OFFERS = 55, 24  # between two pictures; pictures a second a camera has to offer for that to be slow
_MOST, _FEWEST = 0.8, 10  # this share of the pictures, and at least so many of them
_BRIGHTNESS = np.array((0.299, 0.587, 0.114), np.float32)


class LightWatch:
    def __init__(self) -> None:
        self.needed = False
        self.brightness = 255.0  # of the pictures of the last few seconds
        self._last: int | None = None
        self._until = 0
        self._begin(0)

    def update(self, now: int, picture: ImageArray, *, waited_ms: float, offers: float) -> bool:
        """``picture``: RGB. ``waited_ms``: for the camera. ``offers``: its pictures a second, 0 when unknown."""
        if self._last is None:
            self._begin(now + _SETTLES_MS)
        elif now >= self._until - _LOOKS_MS:
            between = now - self._last
            self._pictures += 1
            brightness = float((picture[::16, ::16] @ _BRIGHTNESS).mean())
            self._sum += brightness
            self._dark += brightness < _DARK
            self._slow += offers >= _OFFERS and between > _SLOW_MS and waited_ms > between / 2
        self._last = now
        if now >= self._until:
            enough = max(_MOST * self._pictures, _FEWEST)
            self.needed = max(self._dark, self._slow) >= enough
            if self._pictures:
                self.brightness = self._sum / self._pictures
            self._begin(now)
        return self.needed

    def _begin(self, now: int) -> None:
        self._until = now + _LOOKS_MS
        self._pictures = self._dark = self._slow = 0
        self._sum = 0.0


class Lamp:
    """Whether the edge of the screen should light the room, for somebody who wants that.

    Its own light brightens the picture, which is no reason to turn it off again. So it goes only when the picture is
    much brighter than it has to be, as when somebody switches a real lamp on; and if it was still needed then, it stays
    the next time. Half a minute without a hand, and it is off until the next one: nobody wants a bright edge around a
    film."""

    _BRIGHT, _STAYS_S, _TOO_SOON_S = 90.0, 30.0, 20.0

    def __init__(self) -> None:
        self.on = False
        self._needed = self._kept = False
        self._hand_at: float | None = None
        self._ended_at = -math.inf

    def update(self, now: float, *, hand: bool, needed: bool, brightness: float) -> bool:
        if hand or self._hand_at is None:  # the camera has just started: somebody is about to raise a hand
            self._hand_at = now
        if not self._needed:
            self._needed = needed
            self._kept = self._kept or (needed and now - self._ended_at < self._TOO_SOON_S)
        elif not self._kept and not needed and brightness > self._BRIGHT:
            self._needed, self._ended_at = False, now
        self.on = self._needed and now - self._hand_at < self._STAYS_S
        return self.on
