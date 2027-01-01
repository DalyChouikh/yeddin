"""What Yeddin is doing right now, as properties the interface binds to. The main window and the overlay share it.

Properties change, and signals fire, only when what they show does: most camera frames change nothing here.
"""

from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.domain.gestures import Pose
from yeddin.domain.ports import MouseButton
from yeddin.ui.gesture_guide import TITLES, hints, hold_title

_OFF = ControlStatus(ControlState.DISABLED)
_CLICKS = {MouseButton.LEFT: "Click", MouseButton.RIGHT: "Right click"}
_DRAG_AFTER_S = 0.5  # a button held this long is a drag
_CLICK_SHOWN_S = 0.8
_LIGHT_SHOWN_S, _LIGHT_AGAIN_S = 6.0, 600.0  # said once, and not again for a while


class StatusModel(QObject):
    changed = Signal()
    modeChanged = Signal()
    pressed = Signal()  # a mouse button went down

    def __init__(self, hint_seconds: float, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hint_s = hint_seconds
        self.natural = True  # which way pages scroll: decides what a flick up is called
        self._status = _OFF
        self._shown: tuple[Any, ...] = ()
        self._pressed_at = self._light_at = -1e9
        self._click = ""
        self._pose = Pose.RELAXED
        self._expanded = False
        self._shrink = QTimer(self, singleShot=True)
        self._shrink.timeout.connect(self._collapse)

    # ------------------------------------------------------------------------------------------------ input
    def show(self, status: ControlStatus, *, needs_light: bool = False) -> None:
        """Call it with every frame's status."""
        before, self._status = self._status, status
        now = time.monotonic()
        if needs_light and status.state is not ControlState.DISABLED and now - self._light_at > _LIGHT_AGAIN_S:
            self._light_at = now
        if status.button is not None and before.button is None:
            self._click, self._pressed_at = _CLICKS[status.button], now
            self.pressed.emit()
        if status.pose is not Pose.NONE:
            self._pose = status.pose
        elif status.features is None:
            self._pose = Pose.RELAXED
        if status.slides != before.slides:
            self.modeChanged.emit()
        if status.state is not before.state:
            self._expanded = status.state is not ControlState.DISABLED and self._hint_s > 0
            self._shrink.start(round(self._hint_s * 1000))
            self.modeChanged.emit()
        self._publish()

    def clear(self) -> None:
        self.show(_OFF)

    @Slot()
    def _collapse(self) -> None:
        self._expanded = False
        self._publish()

    def _publish(self) -> None:
        shown = (
            self._status.state, self._pose, self._title(), self._detail(), self._expanded, self._status.anchor,
            round(self._status.hold_progress, 2), self._status.button, self._status.features is None,
            self._status.zooming, self._status.region_moved,
        )  # fmt: skip
        if shown != self._shown:
            self._shown = shown
            self.changed.emit()

    # ----------------------------------------------------------------------------------------------- output
    def _title(self) -> str:
        s = self._status
        if s.hold_goal is not None and s.hold_progress > 0:
            return hold_title(s.state, s.hold_goal)
        return TITLES[s.state]

    def _detail(self) -> str:
        s = self._status
        now = time.monotonic()
        since = now - self._pressed_at
        if s.button is MouseButton.LEFT and since > _DRAG_AFTER_S:
            return "Drag"
        if s.button is not None or since < _CLICK_SHOWN_S:
            return self._click
        if s.action:
            return s.action
        if now - self._light_at < _LIGHT_SHOWN_S and s.state is not ControlState.DISABLED:
            return "More light helps"
        return "Hold an open hand" if s.state is ControlState.SLEEPING and s.hold_progress == 0 else ""

    mode = Property(str, lambda self: self._status.state.value, notify=changed)
    title = Property(str, _title, notify=changed)
    detail = Property(str, _detail, notify=changed)
    pose = Property(str, lambda self: self._pose.value, notify=changed)
    hand = Property(bool, lambda self: self._status.features is not None, notify=changed)
    zooming = Property(bool, lambda self: self._status.zooming, notify=changed)
    hold = Property(float, lambda self: self._status.hold_progress, notify=changed)
    goal = Property(str, lambda self: self._status.hold_goal.value if self._status.hold_goal else "", notify=changed)
    button = Property(str, lambda self: self._status.button.value if self._status.button else "", notify=changed)
    expanded = Property(bool, lambda self: self._expanded, notify=changed)
    #: the point of the hand that drives the cursor, 0..1 in the camera's image; below 0 when there is none
    anchorX = Property(float, lambda self: self._status.anchor[0] if self._status.anchor else -1.0, notify=changed)
    anchorY = Property(float, lambda self: self._status.anchor[1] if self._status.anchor else -1.0, notify=changed)
    #: how far the hand has taken the active region along, as a share of the image
    regionMovedX = Property(float, lambda self: self._status.region_moved[0], notify=changed)
    regionMovedY = Property(float, lambda self: self._status.region_moved[1], notify=changed)
    hints = Property(
        list,
        lambda self: hints(self._status.state, natural=self.natural, slides=self._status.slides),
        notify=modeChanged,
    )
