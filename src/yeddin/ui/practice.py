"""The practice, as properties that QML binds to (see ``application/practice.py`` for what happens in it)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Property, QObject, Signal, Slot

from yeddin.application.engine import FrameResult
from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.practice import BUTTON, BUTTON_HALF, STEPS, TARGET_RADIUS, TARGETS, Practice, PracticeOutput
from yeddin.domain.hand import Handedness


class PracticeModel(QObject):
    changed = Signal()
    moved = Signal()  # the cursor
    finished = Signal()

    def __init__(self, go_to: Callable[[ControlState], None], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._p = Practice(go_to, PracticeOutput())

    @property
    def output(self) -> PracticeOutput:
        return self._p.output

    @property
    def by_hand(self) -> bool:
        return self._p.by_hand

    def show(self, frame: FrameResult, status: ControlStatus, dominant: Handedness) -> None:
        """Call it with every frame."""
        before, cursor = self._look(), self._p.cursor
        tracking, self._p.needs_light = frame.tracking, frame.needs_light
        self._p.feed(tracking.timestamp_ms / 1000.0, status, tuple(h.handedness for h in tracking.hands), dominant)
        if self._p.cursor != cursor:
            self.moved.emit()
        self._tell(before)

    @Slot()
    def skip(self) -> None:
        before = self._look()
        self._p.skip()
        self._tell(before)

    def _look(self) -> tuple[object, ...]:
        p = self._p
        return (p.index, p.cheering, p.tip, p.other_hand, p.pressed, p.target, p.scrolled, p.zoomed, p.track,
                p.playing, p.volume, p.muted, round(p.held, 2))  # fmt: skip

    def _tell(self, before: tuple[object, ...]) -> None:
        if self._p.finished:
            self.finished.emit()
        elif self._look() != before:
            self.changed.emit()

    index = Property(int, lambda self: self._p.index, notify=changed)
    count = Property(int, lambda _: len(STEPS), constant=True)
    name = Property(str, lambda self: self._p.step.name, notify=changed)
    pose = Property(str, lambda self: self._p.step.pose.value, notify=changed)
    motion = Property(str, lambda self: self._p.step.motion, notify=changed)
    words = Property(str, lambda self: self._p.step.words, notify=changed)
    tip = Property(str, lambda self: self._p.tip, notify=changed)
    #: the gesture just worked
    cheering = Property(bool, lambda self: self._p.cheering, notify=changed)
    #: how far the pose that has to be held has come
    held = Property(float, lambda self: self._p.held, notify=changed)
    #: the user shows the hand that Yeddin doesn't follow: "Left" or "Right"
    otherHand = Property(str, lambda self: self._p.other_hand.value if self._p.other_hand else "", notify=changed)

    # what the hand did to the things on the screen; positions are 0..1 on the surface
    cursorX = Property(float, lambda self: self._p.cursor[0], notify=moved)
    cursorY = Property(float, lambda self: self._p.cursor[1], notify=moved)
    pressed = Property(bool, lambda self: self._p.pressed, notify=changed)
    targetX = Property(float, lambda self: TARGETS[self._p.target][0], notify=changed)
    targetY = Property(float, lambda self: TARGETS[self._p.target][1], notify=changed)
    targetRadius = Property(float, lambda _: TARGET_RADIUS, constant=True)
    button = Property(list, lambda _: [*BUTTON, *BUTTON_HALF], constant=True)
    scrolled = Property(int, lambda self: self._p.scrolled, notify=changed)
    zoomed = Property(int, lambda self: self._p.zoomed, notify=changed)
    track = Property(int, lambda self: self._p.track, notify=changed)
    playing = Property(bool, lambda self: self._p.playing, notify=changed)
    volume = Property(float, lambda self: self._p.volume, notify=changed)
    muted = Property(bool, lambda self: self._p.muted, notify=changed)
