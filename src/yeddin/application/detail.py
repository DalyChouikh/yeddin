"""Larger pictures from the camera, once somebody is far away.

Zoomed in, a hand 3 m away is 20 pixels wide in a 640x480 picture, and its fingertips can't be told apart any more: of
53 clicks, 35 were noticed, and 46 from 1280x720 pictures (docs/DIFFICULTIES.md, 2027-01-01). Near the camera the small
ones are enough, and they cost less.

The camera has to be opened again for that, which takes some computers three seconds. So it happens once, in a moment
without a hand, and never back. Somebody who then really uses Yeddin from far away is remembered (``from_afar``): the
next time, the camera begins with large pictures.

Some cameras give large pictures only slowly, and fast gestures need many of them: then Yeddin goes back to the small
ones, and stays there.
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
#: No hand for this long, and the camera may be busy: asleep, and while somebody uses Yeddin and rests the hand.
_ALONE_MS, _RESTS_MS = 500, 1000
_COUNTS, _SETTLES = 45, 10  # pictures that show how fast the camera is, after some to get going
_SLOWER, _SLOW_MS = 1.4, 45.0
_USED_MS = 3000  # of use from far away, and it is worth remembering


class Detail:
    def __init__(self, source: FrameSource, small: tuple[int, int], *, large: bool = False) -> None:
        """``large``: the camera gives large pictures already, as it was remembered."""
        self._source, self._small = source, small
        self._possible = not large and small[0] < LARGE[0]
        self._large = large
        self._between: deque[int] = deque(maxlen=_COUNTS)
        self._before_ms = 0.0
        self._last: int | None = None
        self._ignored = 0
        self._used_ms = 0

    @property
    def from_afar(self) -> bool:
        return self._used_ms >= _USED_MS and self._large and not self._possible

    def update(self, now: int, closeness: float, *, alone_ms: int, awake: bool) -> None:
        """Call it with each picture. ``alone_ms``: how long there has been no hand."""
        between = 0 if self._last is None else now - self._last
        if self._last is not None and self._ignored == 0:
            self._between.append(between)
        self._last, self._ignored = now, max(self._ignored - 1, 0)
        close = closeness >= _CLOSE
        if awake and close and alone_ms == 0:
            self._used_ms += between
        if not self._possible:
            return
        if self._large and len(self._between) == _COUNTS:
            self._possible = False  # either way: it is known now
            if self._too_slow():
                log.info("The camera gives large pictures too slowly: %.0f ms each", statistics.median(self._between))
                self._change(large=False)
        elif (
            not self._large
            and close
            and len(self._between) >= _SETTLES
            and alone_ms >= (_RESTS_MS if awake else _ALONE_MS)
        ):
            self._before_ms = statistics.median(self._between)
            self._change(large=True)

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
        self._large = large
        self._between.clear()
        self._last, self._ignored = None, _SETTLES
