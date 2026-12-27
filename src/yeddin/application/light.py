"""Whether the camera needs more light.

Two signs, both measured (docs/DIFFICULTIES.md, 2026-12-27):

- **The picture is dark.** On public clips darkened step by step, a hand is found in 90% of the pictures in good light,
  in 64% at a mean brightness of 32 and in 47% at 23. Of 50 people's rooms only one is below ``_DARK``, and it is dark.
- **The camera is slow.** In dim light many webcams take fewer pictures, to let in more light for each, and fast
  gestures get lost between them. It counts only where the camera offers more and Yeddin is waiting for it: a busy
  computer isn't helped by a lamp.
"""

from __future__ import annotations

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
            self._dark += float((picture[::16, ::16] @ _BRIGHTNESS).mean()) < _DARK
            self._slow += offers >= _OFFERS and between > _SLOW_MS and waited_ms > between / 2
        self._last = now
        if now >= self._until:
            enough = max(_MOST * self._pictures, _FEWEST)
            self.needed = max(self._dark, self._slow) >= enough
            self._begin(now)
        return self.needed

    def _begin(self, now: int) -> None:
        self._until = now + _LOOKS_MS
        self._pictures = self._dark = self._slow = 0
