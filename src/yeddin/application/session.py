"""A running Yeddin session: the tracking engine plus the controller that acts on its output."""

from __future__ import annotations

from dataclasses import dataclass
from types import TracebackType

from yeddin.application.engine import FrameResult, TrackingEngine
from yeddin.application.gesture_control import ControlState, ControlStatus, GestureController


@dataclass(frozen=True, slots=True, eq=False)
class SessionFrame:
    frame: FrameResult
    control: ControlStatus


class Session:
    """Owns the engine and the gesture controller. Same threading rule as the engine: one thread only, except
    ``set_control_enabled``, ``set_speaking``, ``set_presenting`` and ``go_to``, which may be called from any thread."""

    def __init__(self, engine: TrackingEngine, control: GestureController) -> None:
        self._engine = engine
        self._control = control

    @property
    def source_description(self) -> str:
        return self._engine.source_description

    @property
    def far_aspect(self) -> float:
        return self._engine.far_aspect

    def set_control_enabled(self, enabled: bool) -> None:
        self._control.set_enabled(enabled)

    def set_speaking(self, speaking: bool) -> None:
        self._control.set_speaking(speaking)

    def set_presenting(self, presenting: bool) -> None:
        self._control.set_presenting(presenting)

    def go_to(self, state: ControlState) -> None:
        self._control.go_to(state)

    def replace_control(self, control: GestureController) -> None:
        """Go on with another controller (changed settings), in the mode the user chose: on or off."""
        control.set_enabled(self._control.enabled)
        control.set_speaking(self._control.speaking)
        control.set_presenting(self._control.presenting)
        self._control.close()
        self._control = control
        self._engine.mouse_hand = control.mouse_hand

    def step(self) -> SessionFrame | None:
        frame = self._engine.step()
        if frame is None:
            return None
        status = self._control.update(frame.tracking)
        awake = status.state in (ControlState.MOUSE, ControlState.SWIPE)
        self._engine.both_hands = awake
        self._engine.awake = awake or status.hold_progress > 0
        return SessionFrame(frame, status)

    def close(self) -> None:
        try:
            self._control.close()  # never leave a mouse button pressed
        finally:
            self._engine.close()

    def __enter__(self) -> Session:
        self._engine.start()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()
