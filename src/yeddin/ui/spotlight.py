"""During a presentation, the screen goes darker except around the place somebody points at.

Only in mouse mode, where the finger moves the cursor, and only while it points: an open hand, a fist or no hand at all
turns the light off again.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, QTimer, Slot
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtQuick import QQuickWindow

from yeddin.application.gesture_control import ControlState
from yeddin.domain.gestures import Pose
from yeddin.ui.backend import Backend
from yeddin.ui.overlay import FLAGS, float_window
from yeddin.ui.presenting import Presenting

_COMES_S, _GOES_S = 0.3, 0.7  # of pointing, and of not pointing
_KEEPS = (Pose.POINT, Pose.PINCH_INDEX, Pose.PINCH_MIDDLE)  # a click with it doesn't turn it off
_FOLLOW_MS = 8  # the cursor glides between the pictures of the camera


class Pointing:
    """Whether the hand points for long enough to mean it."""

    def __init__(self) -> None:
        self._since: float | None = None
        self._last = 0.0
        self.on = False

    def update(self, now: float, pose: str) -> bool:
        """``pose``: empty when it doesn't count, as without a hand."""
        if pose == Pose.POINT:
            self._since = now if self._since is None else self._since
            self.on = self.on or now - self._since >= _COMES_S
        else:
            self._since = None
        if pose in _KEEPS:
            self._last = now
        self.on = self.on and now - self._last < _GOES_S
        return self.on


class Spotlight(QObject):
    def __init__(
        self,
        backend: Backend,
        presenting: Presenting,
        window: QQuickWindow,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(backend)
        self._backend, self._presenting, self.window, self._clock = backend, presenting, window, clock
        self._pointing = Pointing()
        self._follow = QTimer(self, interval=_FOLLOW_MS, timerType=Qt.TimerType.PreciseTimer)
        self._follow.timeout.connect(self._move)
        window.setFlags(FLAGS)
        window.visibleChanged.connect(self._on_visible)
        for signal in (backend.frameChanged, backend.phaseChanged, backend.optionsChanged, presenting.changed):
            signal.connect(self._refresh)

    @property
    def shown(self) -> bool:
        return bool(self.window.property("wanted"))

    @Slot()
    def _refresh(self) -> None:
        backend, doing = self._backend, self._backend.doing
        may = backend.live and backend.settings.interface.spotlight and self._presenting.on_this_screen
        counts = may and doing.property("mode") == ControlState.MOUSE.value and not doing.property("zooming")
        pose = str(doing.property("pose")) if counts and doing.property("hand") else ""
        on = self._pointing.update(self._clock(), pose) and counts
        if on == self.shown:
            return
        if on and not self.window.isVisible():
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if screen is None:
                return
            self.window.setScreen(screen)
            self.window.setGeometry(screen.geometry())
        if on:
            self._move()
        self.window.setProperty("wanted", on)

    @Slot()
    def _move(self) -> None:
        at = QCursor.pos() - self.window.position()
        self.window.setProperty("at", at)

    @Slot(bool)
    def _on_visible(self, shown: bool) -> None:
        if shown:
            float_window(self.window)
            self._follow.start()
        else:
            self._follow.stop()

    def close(self) -> None:
        self._follow.stop()
        self.window.close()
