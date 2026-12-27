"""Moves the cursor at the display's pace instead of the camera's.

The camera gives 30 positions a second; sent as they come, the cursor stands still for 33 ms, then jumps. Measured on
tracked hands and a 120 Hz display, each step of the cursor differed from an even movement by 150% on average; with
this class by 32%, with the same delay (docs/DIFFICULTIES.md, 2026-12-23).
"""

from __future__ import annotations

import logging
import threading
import time

from yeddin.domain.filters import Glide
from yeddin.domain.ports import MouseButton, PointerOutput

log = logging.getLogger(__name__)

RATE_HZ = 144
_IDLE_S = 1.0  # how long the thread sleeps when nothing moves, unless it is woken


class SmoothPointer:
    """Implements ``PointerOutput`` around another one: a thread carries the cursor along between two camera frames.

    Buttons and the wheel act at once, exactly where the last ``move_to`` said, before anything else moves.
    """

    def __init__(self, inner: PointerOutput, *, start: bool = True) -> None:
        self._inner = inner
        self._glide = Glide()
        self._lock = threading.Lock()
        self._moving = threading.Event()
        self._closed = threading.Event()
        self._target: tuple[float, float] | None = None
        self._sent: tuple[float, float] | None = None
        self._thread = threading.Thread(target=self._run, name="yeddin-cursor", daemon=True)
        if start:
            self._thread.start()

    @property
    def aspect(self) -> float:
        return self._inner.aspect

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        with self._lock:
            self._target = (x, y)
            self._glide.aim(time.perf_counter(), self._target, velocity)
        self._moving.set()

    def press(self, button: MouseButton) -> None:
        with self._lock:
            self._arrive()
            self._inner.press(button)

    def release(self, button: MouseButton) -> None:
        with self._lock:
            self._arrive()
            self._inner.release(button)

    def scroll(self, units: int) -> None:
        with self._lock:
            self._inner.scroll(units)

    def zoom(self, units: int) -> None:
        with self._lock:
            self._arrive()
            self._inner.zoom(units)

    def end_zoom(self) -> None:
        with self._lock:
            self._inner.end_zoom()

    def close(self) -> None:
        """Stop the thread, with the cursor where it was sent."""
        self._closed.set()
        self._moving.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._inner.close()

    def step(self, now: float) -> bool:
        """Move the cursor to its place at ``now``; False once it has arrived."""
        with self._lock:
            position = self._glide.at(now)
            if position is not None:
                self._send(position)
            return not self._glide.settled

    def _arrive(self) -> None:
        """A button acts at the last target, not on the way to it."""
        if self._target is not None:
            self._glide.jump(time.perf_counter(), self._target)
            self._send(self._target)

    def _send(self, position: tuple[float, float]) -> None:
        x, y = (min(max(v, 0.0), 1.0) for v in position)
        if (x, y) != self._sent:
            self._sent = (x, y)
            self._inner.move_to(x, y)

    def _run(self) -> None:
        while not self._closed.is_set():
            if not self._moving.wait(_IDLE_S):
                continue
            self._moving.clear()
            try:
                while not self._closed.is_set() and self.step(time.perf_counter()):
                    time.sleep(1.0 / RATE_HZ)
            except Exception:
                log.exception("The cursor thread stopped")
                return
