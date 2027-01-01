"""Larger pictures from the camera, while somebody is far away and only there.

Zoomed in, a hand 3 m away is 20 pixels wide in a 640x480 picture, and its fingertips can't be told apart any more: of
53 clicks, 35 were noticed, and 46 from 1280x720 pictures (docs/DIFFICULTIES.md, 2027-01-01). Near the camera the small
ones are enough, and they cost less.

The change may take a camera a moment, so it waits until no hand is there. Some cameras give large pictures only slowly,
and fast gestures need many of them: then Yeddin goes back to the small ones, and stays there.
"""

from __future__ import annotations

import logging
import statistics
import time
from collections import deque

from yeddin.domain.ports import FrameSource, FrameSourceError

log = logging.getLogger(__name__)

LARGE = 1280, 720
_CLOSE = 1.4  # zoomed in by this much, detail is missing
_NEAR_AGAIN_MS = 10_000  # so long without any need for it, and the small pictures come back
_ALONE_MS = 500  # the camera isn't touched sooner after a hand
_COUNTS, _SETTLES = 45, 10  # pictures that show how fast the camera is, after some to get going
_SLOWER, _SLOW_MS = 1.4, 45.0


class Detail:
    def __init__(self, source: FrameSource, small: tuple[int, int]) -> None:
        self._source, self._small = source, small
        self._possible = small[0] < LARGE[0]
        self.large = False
        self._between: deque[int] = deque(maxlen=_COUNTS)
        self._before_ms = 0.0
        self._last: int | None = None
        self._ignored = 0
        self._needed_at = 0

    def update(self, now: int, closeness: float, *, alone_ms: int) -> None:
        """Call it with each picture. ``alone_ms``: how long there has been no hand."""
        if not self._possible:
            return
        if self._last is not None and self._ignored == 0:
            self._between.append(now - self._last)
        self._last, self._ignored = now, max(self._ignored - 1, 0)
        if closeness >= _CLOSE:
            self._needed_at = now
        if alone_ms < _ALONE_MS:
            return
        if not self.large:
            if closeness >= _CLOSE and len(self._between) >= _SETTLES:
                self._before_ms = statistics.median(self._between)
                self._change(large=True)
        elif len(self._between) == _COUNTS and self._too_slow():
            log.info("The camera gives large pictures too slowly: %.0f ms each", statistics.median(self._between))
            self._possible = False
            self._change(large=False)
        elif now - self._needed_at > _NEAR_AGAIN_MS:
            self._change(large=False)

    def _too_slow(self) -> bool:
        between = statistics.median(self._between)
        return between > _SLOW_MS and between > _SLOWER * self._before_ms

    def _change(self, *, large: bool) -> None:
        began = time.perf_counter()
        try:
            self._source.resize(*(LARGE if large else self._small))
        except FrameSourceError as exc:
            if not large:
                raise
            log.warning("No large pictures: %s", exc)
            self._possible = large = False
            self._source.resize(*self._small)
        log.info("%s after %.1f s", self._source.description, time.perf_counter() - began)
        self.large = large
        self._between.clear()
        self._last, self._ignored = None, _SETTLES
