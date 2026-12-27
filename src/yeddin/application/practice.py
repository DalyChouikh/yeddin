"""The practice: one gesture after the other, made for real and answered inside the window.

The controller is the real one, with the same models, holds and thresholds as in use, so what works here works
afterwards. Only its outputs are others (``PracticeOutput``): nothing it does reaches the computer.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.reach import Point
from yeddin.core.settings import ControlSettings, Settings
from yeddin.domain.gestures import Pose
from yeddin.domain.hand import Handedness
from yeddin.domain.ports import MouseButton, SystemKey

PAD_ASPECT = 1.6  # width over height of the surface the cursor moves on
#: Where the circle appears, and the middle of the button (0..1 on both axes).
TARGETS: tuple[Point, ...] = ((0.24, 0.32), (0.76, 0.68))
BUTTON: Point = (0.5, 0.5)
TARGET_RADIUS = 0.15  # in pad heights
BUTTON_HALF = (0.22, 0.17)  # 0..1 on both axes
SCROLL_ENOUGH = 720  # wheel units, either way
ZOOM_ENOUGH = 240  # the same: about a third larger or smaller
ZOOM_LEAST, ZOOM_MOST = -790, 600  # the picture is at most twice as large, and never too small to see
VOLUME_STEP, VOLUME_STEPS = 0.1, 3
TRACKS = 3

CHEER_S = 1.4  # a gesture that worked is enjoyed for this long before the next one
STUCK_S = 9.0  # after this long, the step's tip shows
UNSEEN_S = 2.5
OTHER_HAND_S = 1.2
AGAIN_S = 0.6
ONE_SEEN_S = 3.0  # the window's card hides one side of the picture, so whether both hands are seen is said soon
ONE_HAND_S = 20.0  # who shows only one hand for this long may have only one free: the step for two goes on by itself

_CHANGE_S = ControlSettings().switch_hold_s  # an open hand held this long changes the mode
SLEEP_S = _CHANGE_S + ControlSettings().sleep_hold_s  # and this long, from its beginning, it ends in sleep

_NO_HAND = "Raise your hand so that the camera sees it."
_DARK = "More light helps Yeddin see your hand."
_AGAIN = "Lower your hand, then hold it up again."
_BOTH = "Yeddin sees one hand. Show both, or wait to go on."
_KEEP = "The mode changed. Keep holding to sleep."
_NOT_YET = "Too short. Keep it open and still for 3 seconds."


@dataclass(frozen=True, slots=True)
class Step:
    name: str
    pose: Pose
    motion: str  # how the drawn hand moves (see ActingHand.qml)
    words: str
    tip: str
    start: ControlState  # the mode it begins in
    leads_to: ControlState | None = None  # the mode that ends it
    through: ControlState | None = None  # a mode it may pass on the way
    both_hands: bool = False


_MOUSE, _SWIPE, _ASLEEP = ControlState.MOUSE, ControlState.SWIPE, ControlState.SLEEPING
STEPS = (
    Step("wake", Pose.OPEN_PALM, "hold", "Hold up an open hand", "Spread your fingers, palm to the camera.",
         _ASLEEP, _MOUSE),
    Step("move", Pose.POINT, "horizontal", "Point, and move into the circle",
         "Only the index finger up. Move your whole hand.", _MOUSE),
    Step("click", Pose.PINCH_INDEX, "pinch", "Move to the button and pinch",
         "Touch your thumb with the tip of your index finger, then let go.", _MOUSE),
    Step("scroll", Pose.TWO_FINGERS, "vertical", "Two fingers, then move up or down",
         "Index and middle finger apart, the others closed.", _MOUSE),
    Step("zoom", Pose.PINCH_INDEX, "outward", "Pinch with both hands, pull apart",
         "Pinch with both at the same moment, then move them.", _MOUSE, both_hands=True),
    Step("zoom_out", Pose.PINCH_INDEX, "inward", "Pinch with both hands, push together",
         "Begin with your hands apart. Pinch with both, then move them.", _MOUSE, both_hands=True),
    Step("switch", Pose.OPEN_PALM, "hold", "Hold an open hand to switch mode",
         "Spread your fingers, and don't move.", _MOUSE, _SWIPE),
    Step("track", Pose.POINT, "right", "Point, and flick to the right",
         "Index finger up. Quick and short, like turning a page.", _SWIPE),
    Step("track_back", Pose.POINT, "left", "Point, and flick to the left",
         "Quick and short again, the other way.", _SWIPE),
    Step("pause", Pose.PINCH_INDEX, "pinch", "Pinch once, quickly, to pause",
         "Touch and let go at once, without moving your hand.", _SWIPE),
    Step("volume", Pose.THUMBS_UP, "", "Thumb up for more volume", "Close your fingers, thumb to the ceiling.", _SWIPE),
    Step("volume_down", Pose.THUMBS_DOWN, "", "Thumb down for less volume", "Close your fingers, thumb to the floor.",
         _SWIPE),
    Step("mute", Pose.FIST, "hold", "Hold a fist to mute", "Close all your fingers, and don't move.", _SWIPE),
    Step("sleep", Pose.OPEN_PALM, "stay", "Hold an open hand for 3\u00a0seconds\u00a0to\u00a0sleep",
         "Spread your fingers, and don't move until the ring closes.", _SWIPE, _ASLEEP, _MOUSE),
    Step("begin", Pose.OPEN_PALM, "hold", "Now for real: hold up an open hand",
         "From here on, your hand moves the real cursor.", _ASLEEP, _MOUSE),
)  # fmt: skip


def practice_settings(settings: Settings) -> Settings:
    """The user's own, except that swipes are for videos, which has more to show, and that a hand lowered between two
    steps doesn't end the mouse mode."""
    return replace(settings, control=replace(settings.control, swipes_for="videos", sleep_after_s=3600.0))


class PracticeOutput:
    """Takes the place of the system's mouse and keys. It is written on the tracking thread and read on another."""

    aspect = PAD_ASPECT

    def __init__(self) -> None:
        self.events: deque[tuple[str, object]] = deque()

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        self.events.append(("move", (x, y)))

    def press(self, button: MouseButton) -> None:
        self.events.append(("press", button))

    def release(self, button: MouseButton) -> None:
        self.events.append(("release", button))

    def scroll(self, units: int) -> None:
        self.events.append(("scroll", units))

    def zoom(self, units: int) -> None:
        self.events.append(("zoom", units))

    def end_zoom(self) -> None:
        pass

    def tap(self, key: SystemKey) -> None:
        self.events.append(("tap", key))

    def close(self) -> None:
        pass


class Practice:
    """Which step the user is at, and what their hand did to the things on the screen.

    ``go_to`` puts the controller into a mode without a gesture, for a step that was skipped or a mode that was left by
    accident."""

    def __init__(self, go_to: Callable[[ControlState], None], output: PracticeOutput) -> None:
        self.output = output
        self._go_to = go_to
        self.index = 0
        self.finished = False
        self.by_hand = False  # finished with the last gesture, not skipped
        self.cheering = False
        self.tip = ""
        self.needs_light = False
        self.held = 0.0  # 0..1: how far the pose that has to be held for this step has come
        self.other_hand: Handedness | None = None  # the user shows this hand, and Yeddin follows the other one
        # what the things on the screen show
        self.cursor: Point = BUTTON
        self.pressed = False
        self.target = 0
        self.scrolled = 0
        self.zoomed = 0
        self.track = 0
        self.playing = True
        self.volume = 0.4
        self.muted = False
        self._settled = False  # the controller is in the step's mode
        self._since = math.nan  # the step's beginning, then the moment it worked; none before its first picture
        self._seen_at = 0.0
        self._other_since: float | None = None
        self._again_since: float | None = None
        self._both_at = 0.0  # when both hands were last seen, or nobody's, or the step began
        self._turned = 0  # how often this step turned the volume its way
        self._held_from: float | None = None  # on the way to sleep: when the open hand began to count
        self._sleep_tip = ""  # from the moment the mode changes on that way
        self._zoom_from: int | None = None  # this step's smallest picture, or its largest if it is to get smaller

    @property
    def step(self) -> Step:
        return STEPS[self.index]

    def skip(self) -> None:
        self._next()

    def feed(self, now: float, status: ControlStatus, hands: tuple[Handedness, ...], dominant: Handedness) -> None:
        """One camera picture: the controller's answer to it, and which hands were in it."""
        if self.finished:
            return
        if math.isnan(self._since):
            self._since = self._seen_at = self._both_at = now
        worked = self._drain()
        if self.cheering:
            if now - self._since >= CHEER_S:
                self._next()
            return
        self.held = self._hold(now, status)
        self._advise(now, status, hands, dominant)
        step, state = self.step, status.state
        if step.both_hands and now - self._both_at > ONE_HAND_S:
            while self.step.both_hands:
                self._next()
            return
        if not self._settled:
            if state is not step.start:
                self._go_to(step.start)
                return
            self._settled = True
        if state is step.leads_to or worked:
            self.cheering, self._since, self.tip, self.held = True, now, "", 0.0
        elif state not in (step.start, step.through):
            self._settled = False

    # -------------------------------------------------------------------------------------------- internals
    def _next(self) -> None:
        if self.index + 1 == len(STEPS):
            self.finished, self.by_hand = True, self.cheering
        else:
            self.index += 1
        self.cheering = self._settled = False
        self._since = math.nan
        self._again_since = self._zoom_from = self._held_from = None
        self._sleep_tip = ""
        self._turned = 0
        self.tip, self.held = "", 0.0

    def _hold(self, now: float, status: ControlStatus) -> float:
        """How far the held pose has come. The way to sleep is a single one here, though the mode changes on it: whoever
        sees that takes it for the end."""
        step, goal = self.step, status.hold_goal
        if step.leads_to is not _ASLEEP:
            return status.hold_progress if goal is (step.leads_to or SystemKey.MUTE) else 0.0
        if goal is _MOUSE or goal is _SWIPE:
            self._held_from = now - status.hold_progress * _CHANGE_S
        elif status.pose is Pose.OPEN_PALM and self._held_from is not None:  # at first, no goal is named here
            self._sleep_tip = _KEEP
            return min((now - self._held_from) / SLEEP_S, 1.0)
        else:
            self._held_from = None
        if self._sleep_tip:
            self._sleep_tip = _NOT_YET
        return 0.0 if self._held_from is None else (now - self._held_from) / SLEEP_S

    def _advise(self, now: float, status: ControlStatus, hands: tuple[Handedness, ...], dominant: Handedness) -> None:
        palm = Pose.OPEN_PALM
        if self.step.pose is palm and status.pose is palm and status.hold_goal is None:
            # still the hand that ended the step before: it leads nowhere until it is made anew
            self._again_since = now if self._again_since is None else self._again_since
        else:
            self._again_since = None
        both = self.step.both_hands  # so neither is the wrong one
        if hands and dominant not in hands and not both:
            self._other_since = now if self._other_since is None else self._other_since
            if now - self._other_since > OTHER_HAND_S:
                self.other_hand = hands[0]
        elif hands:
            self._other_since = self.other_hand = None
        if hands:
            self._seen_at = now
        if len(hands) > 1 or now - self._seen_at > UNSEEN_S:
            self._both_at = now
        if self.other_hand is not None:
            self.tip = f"This is your {self.other_hand.value.lower()} hand."
        elif self._sleep_tip:
            self.tip = self._sleep_tip
        elif now - self._seen_at > UNSEEN_S:
            self.tip = _DARK if self.needs_light else _NO_HAND
        elif self._again_since is not None and now - self._again_since > AGAIN_S:
            self.tip = _AGAIN
        else:
            alone = both and now - self._both_at > ONE_SEEN_S
            self.tip = _BOTH if alone else self.step.tip if now - self._since > STUCK_S else ""

    def _drain(self) -> bool:
        """Let what the hand did act on the things on the screen. True if it is what the step asks for."""
        worked = False
        while self.output.events:
            kind, what = self.output.events.popleft()
            did = self._act(kind, what)
            worked = worked or (did and self._settled and not self.cheering)
        return worked

    def _act(self, kind: str, what: object) -> bool:
        name = self.step.name
        match kind, what:
            case "move", (float(x), float(y)):
                self.cursor = (x, y)
                if name == "move" and self._settled and self._near(TARGETS[self.target]):
                    if self.target + 1 == len(TARGETS):
                        return True
                    self.target += 1
            case "press", button:
                self.pressed = True
                (x, y), (cx, cy), (w, h) = self.cursor, BUTTON, BUTTON_HALF
                return name == "click" and button is MouseButton.LEFT and abs(x - cx) <= w and abs(y - cy) <= h
            case "release", _:
                self.pressed = False
            case "scroll", int(units):
                before, self.scrolled = self.scrolled, self.scrolled + units
                return name == "scroll" and abs(before) < SCROLL_ENOUGH <= abs(self.scrolled)
            case "zoom", int(units):
                return self._zoom(units, {"zoom": 1, "zoom_out": -1}.get(name, 0))
            case "tap", SystemKey() as key:
                return self._tap(name, key)
        return False

    def _zoom(self, units: int, way: int) -> bool:
        """``way``: 1 if the picture is to get larger, -1 if smaller. What counts is how far it has come from where it
        turned, so that who first moved the wrong way needn't make up for that."""
        if self._zoom_from is None:
            self._zoom_from = self.zoomed
        self.zoomed = min(max(self.zoomed + units, ZOOM_LEAST), ZOOM_MOST)
        self._zoom_from = (min if way > 0 else max)(self._zoom_from, self.zoomed)
        return way != 0 and abs(self.zoomed - self._zoom_from) >= ZOOM_ENOUGH

    def _tap(self, name: str, key: SystemKey) -> bool:
        match key:
            case SystemKey.NEXT_TRACK | SystemKey.PREVIOUS_TRACK:
                on = key is SystemKey.NEXT_TRACK
                self.track += 1 if on else -1
                return name == ("track" if on else "track_back")
            case SystemKey.PLAY_PAUSE:
                self.playing = not self.playing
                return name == "pause"
            case SystemKey.VOLUME_UP | SystemKey.VOLUME_DOWN:
                up = key is SystemKey.VOLUME_UP
                self.volume = min(max(self.volume + (VOLUME_STEP if up else -VOLUME_STEP), 0.0), 1.0)
                self.muted = False
                self._turned += name == ("volume" if up else "volume_down")
                return self._turned >= VOLUME_STEPS
            case SystemKey.MUTE:
                self.muted = not self.muted
                return name == "mute"
        return False

    def _near(self, target: Point) -> bool:
        dx, dy = (self.cursor[0] - target[0]) * PAD_ASPECT, self.cursor[1] - target[1]
        return math.hypot(dx, dy) <= TARGET_RADIUS
