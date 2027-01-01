"""What each mode offers, in the words and hands the interface shows."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from yeddin.application.gesture_control import ControlState
from yeddin.domain.gestures import Pose
from yeddin.domain.ports import SystemKey


@dataclass(frozen=True, slots=True)
class Hint:
    pose: str  # the hand to draw, and the pose that lights this row up
    gesture: str
    action: str
    motion: str = ""  # how the drawn hand moves: "pinch", "vertical", "horizontal", "hold", "tilt", "apart"


_ZOOM = Hint(Pose.PINCH_INDEX, "Pinch with both hands", "Zoom", "apart")
_ALWAYS = (
    Hint(Pose.THUMBS_UP, "Thumb up or down", "Volume", "tilt"),
    Hint(Pose.FIST, "Hold a fist", "Mute", "hold"),
    Hint(Pose.OPEN_PALM, "Hold an open hand", "Switch mode", "hold"),
    Hint(Pose.OPEN_PALM, "Keep it open", "Sleep", "stay"),
)
HINTS: dict[ControlState, tuple[Hint, ...]] = {
    ControlState.MOUSE: (
        Hint(Pose.POINT, "Point", "Move", "horizontal"),
        Hint(Pose.PINCH_INDEX, "Pinch", "Click, drag", "pinch"),
        Hint(Pose.PINCH_MIDDLE, "Tap the middle finger", "Right click", "pinch"),
        Hint(Pose.TWO_FINGERS, "V, up or down", "Scroll", "vertical"),
        _ZOOM,
        *_ALWAYS,
    ),
    ControlState.SWIPE: (
        Hint(Pose.POINT, "Flick up or down", "Next, previous", "vertical"),
        Hint(Pose.POINT, "Flick left or right", "Change track", "horizontal"),
        Hint(Pose.PINCH_INDEX, "Pinch quickly", "Play, pause", "pinch"),
        Hint(Pose.PINCH_INDEX, "Pinch and pull", "Scroll", "vertical"),
        Hint(Pose.PINCH_INDEX, "Pull it aside and hold", "Forward, back", "horizontal"),
        _ZOOM,
        *_ALWAYS,
    ),
    ControlState.SLEEPING: (Hint(Pose.OPEN_PALM, "Hold an open hand", "Wake", "hold"),),
    ControlState.DISABLED: (),
}
_SLIDES = (  # swipe mode, when it is for slides
    Hint(Pose.POINT, "Flick right or up", "Next slide", "horizontal"),
    Hint(Pose.POINT, "Flick left or down", "Previous slide", "horizontal"),
    Hint(Pose.PINCH_INDEX, "Pinch and pull", "Scroll", "vertical"),
    _ZOOM,
    *_ALWAYS,
)
TITLES = {
    ControlState.MOUSE: "Mouse",
    ControlState.SWIPE: "Swipe",
    ControlState.SLEEPING: "Asleep",
    ControlState.DISABLED: "Paused",
}
_HOLD_TITLES: dict[ControlState | SystemKey, str] = {
    ControlState.MOUSE: "Mouse",
    ControlState.SWIPE: "Swipe",
    ControlState.SLEEPING: "Going to sleep",
    SystemKey.MUTE: "Mute",
}
_NOT_NATURAL = {
    "Next, previous": "Previous, next",
    "Flick right or up": "Flick right or down",
    "Flick left or down": "Flick left or up",
}


def hints(state: ControlState, *, natural: bool = True, slides: bool = False) -> list[dict[str, str]]:
    """The gestures of a mode, as QML reads them. ``natural``: content follows the hand, so up is next."""
    rows = [asdict(h) for h in (_SLIDES if slides and state is ControlState.SWIPE else HINTS[state])]
    return [{k: str(v) if natural else _NOT_NATURAL.get(v, str(v)) for k, v in row.items()} for row in rows]


def hold_title(state: ControlState, goal: ControlState | SystemKey) -> str:
    """What a pose held from ``state`` towards ``goal`` is doing."""
    return "Waking up" if state is ControlState.SLEEPING else _HOLD_TITLES[goal]
