"""Yeddin's modes, and what each gesture does in them (team decision, 2026-12-09; docs/SPEC.md).

States
- DISABLED: switched off by the user (toggle or global hotkey). Nothing is sent to the system.
- SLEEPING: waiting. Holding an open palm for ``wake_hold_s`` goes to mouse mode.
- MOUSE: the hand moves the cursor, pinches click and drag (``CursorControl``). A V sign moved up or down scrolls.
  Holding an open palm still for ``switch_hold_s`` goes to swipe mode. The hand gone for ``sleep_after_s`` puts
  Yeddin to sleep. Neither happens while somebody speaks to the keyboard (``set_speaking``): it needs mouse mode, and
  whoever speaks lowers the hand or lets it rest.
- SWIPE: the cursor stays where it is. Pinching takes hold of the page, as a finger on a phone: it follows the hand,
  a flick keeps it going, and a pinch flicked sideways changes track. A pinch pulled sideways and held there goes on or
  back in the video for as long as it is held, faster the farther out it is (the arrow keys, again and again). A swipe
  made pointing goes to the next or the previous video (up/down: ``swipe_notches`` wheel notches) or track (left/right),
  and a quick pinch in one place plays
  or pauses. For slides (``swipes_for``, ``set_presenting``), every swipe turns one page instead (Page Down and Page Up,
  what a presenter's clicker sends), and neither a quick pinch nor one pulled sideways does anything: people pinch the
  air while they talk. Holding an open palm still goes back to mouse mode.
  The hand leaving the image doesn't put it to sleep: watching reels, the hand rests between swipes.
In both modes, thumbs up or down held changes the volume, a fist held still for ``mute_hold_s`` switches the sound off
or on again, an open palm kept up for ``sleep_hold_s`` after it switched the mode puts Yeddin to sleep, and two pinching
hands zoom as they move apart or together (``yeddin.application.zoom``).

Why the fist mutes and the open palm sleeps (2026-12-25; until then the fist slept): a fist is what most of the other
apps use to mute. An open hand resting in view was the most common accident, and now the worst it does is to put Yeddin
to sleep. A fist named by mistake was held for 1 s about 0.65 times a minute in the recordings, mostly in hands waved on
purpose, so it has to be still as well.

Why two modes: moving the cursor quickly across the screen is the same movement as a swipe. During mouse use, the
swipe detector found 2 swipes nobody made in 2.8 minutes (docs/DIFFICULTIES.md), so swipes only act in swipe mode.

Why a pinch as well as swipes: a swipe has to be told apart from the hand coming back and from moving about, by its
shape alone. With a pinch, the user says when the movement starts and ends, and brings the hand back with the fingers
open. It is how headsets scroll, and it needs no swipe model.

Holds: the pose model names the right pose in about 97% of the frames, so a strict 0.8 s hold (about 24 frames)
would often be broken by one wrong frame. A held pose survives other poses for up to ``hold_grace_s``, and a
single frame named a still pose (a fist, a V sign…) only pauses the cursor. After a hold did what it does, the pose must
end before it counts again; only the palm that switched the mode goes on, towards sleep.

Switching between mouse and swipe mode: an open hand is the most natural resting and moving pose, and with a 0.8 s
hold the training recordings switched by accident 2 times a minute (5 a minute while people moved their hands
freely). The switch needs a longer hold (``switch_hold_s``) with the hand still (``switch_max_speed``): 0.25 a minute
on the training recordings, 0.93 on the test ones. Waking from sleep keeps the short hold.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from yeddin.application.gesture_recognition import Recognition
from yeddin.application.lasting_pinch import LastingPinch, still_pinched
from yeddin.application.mouse_control import CursorControl
from yeddin.application.pinch import PinchDetector
from yeddin.application.reach import Point
from yeddin.application.scrolling import NOTCH, DragScroll
from yeddin.application.speed import PACE_FRAMES, PACE_S, Speed, palm_in_image
from yeddin.application.zoom import OtherHand, Zoom
from yeddin.core.settings import ControlSettings
from yeddin.domain.geometry import HandFeatures, hand_features, knuckle_centre
from yeddin.domain.gestures import STILL, Pose, PoseReading, fingers_meet
from yeddin.domain.hand import Hand, Handedness, TrackingResult
from yeddin.domain.ports import KeyOutput, MouseButton, PointerOutput, PoseClassifier, SystemKey

#: How long the last action stays in the status (for the preview).
ACTION_SHOWN_S = 1.0
#: The hand gone this long lets go of a held button, and the cursor picks the hand up again where it comes back.
_LOST_S = 0.5
_LOST_CURSOR_S = 0.15
#: After a pinch in swipe mode, swipes don't count for this long: the same movement is still in the swipe model's view.
_AFTER_TOUCH_S = 0.8
#: Unless the pinch began this shortly before a swipe to the side: the thumb met the finger as the hand flew. A swipe up
#: or down looks like a pinch that pulls the page, so there the pinch must have begun during the swipe itself: no swipe
#: is named within its first tenth of a second.
_BRUSH_S, _BRUSH_UP_DOWN_S = 0.3, 0.1
#: A pinch flicked sideways: at least this far (palm lengths), and this much more sideways than up or down.
_FLICK_TRAVEL, _FLICK_SIDEWAYS = 0.6, 1.5
#: Not the other way when the pinch began this soon after a swipe: the hand comes back, and the thumb met the finger.
_FLICK_BACK_S = 2.0
#: A fist starts to count this long after a swipe: a finger that has flicked down looks like one.
_FIST_AFTER_SWIPE_S = 1.0
#: A pinch pulled this far to the side (palm lengths) skips through the video once the hand has been calm for a moment
#: (palm lengths a second). That tells it from a flick, which is let go while the hand flies. Back in the middle it
#: pauses, and beyond it goes the other way.
_SKIP_BEGINS, _SKIP_PAUSES = 0.35, 0.2
#: A pinch that looked like a fist for a while counts on from where it began only if it was pulled as far as this: a
#: resting hand also drifts a little.
_SKIP_BEGINS_DOUBTFUL = 1.0
_SKIP_CALM, _SKIP_CALM_S = 1.2, 0.2
#: Fingers that meet while the hand already flies are a pinch only once it is calmer. The pull still counts from where
#: they met, if that was so short a time ago and no swipe was made meanwhile.
_SKIP_MET_S = 0.7
#: So long from one step to the next: just beyond the beginning, and as far out as makes it faster (palm lengths).
_SKIP_EVERY_S, _SKIP_FAST_S, _SKIP_FARTHEST = 0.5, 0.2, 1.2
#: It goes on when the fingers only seemed to open for this long.
_SKIP_MISSED_S = 0.3
_TOUCH_SLOP = 0.12  # palm lengths a pinch moves before the page follows, so a sideways flick doesn't scroll
#: A quick pinch: at most this long, hardly moving (palm lengths), and named an index pinch by the model in at least two
#: frames and half of them. A pointing hand rests its thumb near the index finger, so the fingertips must have met
#: (``_TAP_TOUCH``, palm lengths), having been apart just before (``_TAP_OPEN``) and being apart again after. Where the
#: picture was looked at (``Hand.touch``), it says all of this instead.
_TAP_S, _TAP_TRAVEL, _TAP_SURE = 0.5, 0.2, 0.5
_TAP_TOUCH, _TAP_OPEN, _TAP_OPEN_S = 0.24, 0.30, 0.4
#: Then it waits this long, in case the fingers only brushed as the hand set off for a swipe: a hand that moves farther
#: than this (palm lengths) meanwhile isn't pinching to play or pause. Nor is one that comes back after a swipe.
_TAP_WAIT_S, _TAP_LEAVES = 0.25, 0.25
_TAP_AFTER_SWIPE_S = 0.6
#: Nor is one that flew just before (palm lengths a second), swipe or not: a thumb can brush the index when a flick
#: ends. In the test recordings, the hand did at most 1.9 before a quick pinch, and over 2.5 in most flicks to the side.
_TAP_FLEW, _TAP_AFTER_FLIGHT_S = 2.5, 0.9
_STAYING_S = 0.6  # a palm kept up this long after a switch: from here on, the interface shows it leads to sleep
#: Whether the hand is still: over this long, and with fewer frames than this it isn't known, and counts as not still.
_SPEED_WINDOW_S, _SPEED_MIN_FRAMES = 0.3, 4


class ControlState(StrEnum):
    DISABLED = "disabled"
    SLEEPING = "sleeping"
    MOUSE = "mouse"
    SWIPE = "swipe"


@dataclass(frozen=True, slots=True)
class ControlStatus:
    """Snapshot for the UI (read-only, safe to pass between threads)."""

    state: ControlState
    pose: Pose = Pose.NONE  # the held pose
    hold_progress: float = 0.0  # 0..1 while a pose that has to be held is held
    hold_goal: ControlState | SystemKey | None = None  # what that hold leads to
    features: HandFeatures | None = None
    anchor: Point | None = None  # in image coordinates (what the preview shows)
    cursor: Point | None = None  # normalised desktop coordinates, in mouse mode
    button: MouseButton | None = None  # currently held button
    action: str = ""  # the last action, for ACTION_SHOWN_S
    clicks: int = 0  # left clicks so far, so that none is missed when a frame is
    zooming: bool = False  # both hands pinch
    region_moved: Point = (0.0, 0.0)  # how far the hand has taken the active region along, in image coordinates
    slides: bool = False  # whether swipes turn slides


class SwipeSource(Protocol):
    """Swipes from the stream of frames (``SwipeDetector``)."""

    def update(self, t_ms: int, hand: Hand | None) -> Recognition | None: ...

    def reset(self) -> None: ...


_VOLUME = {Pose.THUMBS_UP: SystemKey.VOLUME_UP, Pose.THUMBS_DOWN: SystemKey.VOLUME_DOWN}
_PALM_GOAL = {
    ControlState.SLEEPING: ControlState.MOUSE,
    ControlState.MOUSE: ControlState.SWIPE,
    ControlState.SWIPE: ControlState.MOUSE,
}
_TRACKS = {"swipe_left": SystemKey.PREVIOUS_TRACK, "swipe_right": SystemKey.NEXT_TRACK}
_PAGES = {"swipe_left": SystemKey.PREVIOUS_PAGE, "swipe_right": SystemKey.NEXT_PAGE}
_ACTION_NAMES = {
    SystemKey.VOLUME_UP: "Volume up",
    SystemKey.VOLUME_DOWN: "Volume down",
    SystemKey.MUTE: "Mute",
    SystemKey.PLAY_PAUSE: "Play, pause",
    SystemKey.NEXT_TRACK: "Next track",
    SystemKey.PREVIOUS_TRACK: "Previous track",
    SystemKey.NEXT_PAGE: "Next",
    SystemKey.PREVIOUS_PAGE: "Previous",
    SystemKey.FORWARD: "Forward",
    SystemKey.BACK: "Back",
}


class _Hold:
    """The pose being held, since when, and whether its hold was already used. A new pose takes over once the held
    one hasn't been named for ``grace_s``; its time counts from its first frame."""

    def __init__(self, grace_s: float) -> None:
        self._grace_s = grace_s
        self.clear()

    def clear(self) -> None:
        self.pose = Pose.NONE
        self.since = 0.0
        self._seen = -math.inf
        self._next: tuple[Pose, float] | None = None  # another pose named since then, and since when
        self.used = False
        self.switched_at: float | None = None  # when this hold switched between the mouse and swipe mode

    def update(self, now: float, pose: Pose) -> None:
        if pose is self.pose:
            self._seen, self._next = now, None
            return
        if self._next is None or self._next[0] is not pose:
            self._next = (pose, now)
        if now - self._seen > self._grace_s:
            (self.pose, self.since), self._seen, self._next, self.used = self._next, now, None, False
            self.switched_at = None

    def seconds(self, now: float) -> float:
        return now - self.since


@dataclass(slots=True)
class _Touch:
    """A pinch holding the page in swipe mode: where it began and is now, in the user's view (image heights)."""

    start: Point
    palm: float
    now: Point
    began: float
    met: Point  # where the fingers met, if that was before it began: a pull counts from there
    caught: bool  # it stopped a page that was still scrolling, as a finger does
    scrolling: bool = False
    farthest: float = 0.0  # from the start, in palm lengths
    frames: int = 0
    sure: int = 0  # frames that the model names an index pinch
    opened: bool = False  # the fingers were open just before
    nearest: float = math.inf  # thumb to index, in palm lengths
    spent: bool = False  # it was part of a swipe that counted: it does nothing itself
    skips: bool = False  # it goes through the video
    skips_at: float = 0.0  # when the next step is due
    calm_since: float = math.inf
    tallest: float = 0.0  # how far up or down it has been, in palm lengths: a page that was scrolled stays one
    seen_again: Point | None = None  # where it stopped looking like a fist

    def travel(self) -> tuple[float, float]:
        return self._way(self.start)

    def pull(self) -> tuple[float, float]:
        """As ``travel``, with what it went before it was calm enough for a pinch."""
        return self._way(self.met)

    def goes_on_from(self, where: Point) -> None:
        """What it did while the fingers couldn't be made out counts for nothing, but for a pull that went far."""
        self.start = self.now = self.seen_again = where
        self.tallest = 0.0

    def _way(self, start: Point) -> tuple[float, float]:
        return (self.now[0] - start[0]) / self.palm, (self.now[1] - start[1]) / self.palm

    def is_tap(self, now: float) -> bool:
        return (
            not self.scrolling
            and not self.caught
            and not self.spent
            and not self.skips
            and now - self.began <= _TAP_S
            and self.farthest <= _TAP_TRAVEL
            and self.sure >= max(2, _TAP_SURE * self.frames)
            and self.opened
            and self.nearest <= _TAP_TOUCH
        )


@dataclass(slots=True)
class _Tap:
    """A quick pinch that waits to be sure of itself."""

    at: float
    where: Point
    palm: float
    opened: bool = False  # the fingers opened again


class GestureController:
    """Not thread-safe except ``set_enabled``, ``set_speaking``, ``set_presenting`` and ``go_to``: call
    ``update``/``close`` from the tracking thread only."""

    def __init__(
        self,
        settings: ControlSettings,
        pointer: PointerOutput,
        keys: KeyOutput,
        classifier: PoseClassifier,
        swipes: SwipeSource | None,
        *,
        mirrored: bool,
    ) -> None:
        self._s = settings
        self._pointer = pointer
        self._keys = keys
        self._classifier = classifier
        self._swipes = swipes
        self._mirrored = mirrored
        self._zoom, self._other_hand = Zoom(pointer), OtherHand(settings, classifier)
        self._cursor = CursorControl(
            settings,
            pointer,
            mirrored=mirrored,
            may_wait=lambda now, pinch: self._zoom.waits(now, pinch, self._other_hand),
        )
        self._pinch = PinchDetector(settings)  # swipe mode's; mouse mode has its own
        self._lasting = LastingPinch(settings.hold_grace_s)
        self._touch: _Touch | None = None
        self._met: Point = (0.0, 0.0)  # where the fingers last met
        self._skipped: _Touch | None = None  # a pinch that went through the video until the fingers opened
        self._touch_began = -math.inf  # when the last pinch began
        self._touched_at = -math.inf  # when a pinch that did something let go
        self._tap: _Tap | None = None
        self._open_at = -math.inf  # when thumb and index were last apart
        self._flew_at = -math.inf  # when the hand was last too fast for a quick pinch
        self._swiped_at, self._swiped = -math.inf, ""
        self._fist_still_since = math.inf
        self._go_to: ControlState | None = None
        self._requested_enabled = threading.Event()
        if settings.enabled_on_start:
            self._requested_enabled.set()
        self._speaking, self._presenting = threading.Event(), threading.Event()
        self._spoke_at = -math.inf
        self._state = ControlState.DISABLED
        self._hold = _Hold(settings.hold_grace_s)
        self._speed = Speed(_SPEED_WINDOW_S, _SPEED_MIN_FRAMES)
        self._pace = Speed(PACE_S, PACE_FRAMES, firm=True)  # a hand that flies doesn't click
        self._last_seen = 0.0
        self._volume_at: tuple[SystemKey, float] | None = None  # the key the thumbs hold and when it next steps
        self._scroll = DragScroll(pointer, settings.scroll_gain, natural=settings.natural_scroll)
        self._action = ""
        self._action_at = -math.inf

    # ------------------------------------------------------------------------------------------- public API
    def set_enabled(self, enabled: bool) -> None:
        """Thread-safe: takes effect on the next ``update``."""
        if enabled:
            self._requested_enabled.set()
        else:
            self._requested_enabled.clear()

    def set_speaking(self, speaking: bool) -> None:
        """Thread-safe: whether somebody speaks to the keyboard."""
        if speaking:
            self._speaking.set()
        else:
            self._speaking.clear()

    @property
    def speaking(self) -> bool:
        return self._speaking.is_set()

    def set_presenting(self, presenting: bool) -> None:
        """Thread-safe: whether a presentation is running."""
        if presenting:
            self._presenting.set()
        else:
            self._presenting.clear()

    @property
    def presenting(self) -> bool:
        return self._presenting.is_set()

    def go_to(self, state: ControlState) -> None:
        """Thread-safe: be in ``state`` from the next ``update`` on, without a gesture (the practice needs it)."""
        self._go_to = state

    @property
    def enabled(self) -> bool:
        return self._requested_enabled.is_set()

    @property
    def mouse_hand(self) -> Handedness:
        return self._s.dominant_hand

    def update(self, tracking: TrackingResult) -> ControlStatus:
        now = tracking.timestamp_ms / 1000.0
        self._follow_requests()
        if self._state is ControlState.DISABLED:
            return ControlStatus(ControlState.DISABLED, slides=self._for_slides)

        if self.speaking:
            self._spoke_at = now
        hand = self._dominant(tracking.hands)
        self._other_hand.update(now, self._other(tracking.hands) if self._awake else None)
        if self._scroll.coast(now):
            self._show("Scrolling", now)
        if self._state is ControlState.SWIPE and self._swipes is not None:
            swipe = self._swipes.update(tracking.timestamp_ms, hand)
            if swipe is not None and not self._zoom.active and self._swipe_counts(now, swipe):
                self._on_swipe(now, swipe)
        if hand is None:
            return self._no_hand(now)

        if now - self._last_seen > _LOST_CURSOR_S:
            self._cursor.pause()
        self._last_seen = now
        features, reading = self._read(now, hand)
        anchor = knuckle_centre(hand)
        if _TAP_FLEW < self._pace.update(now, hand, anchor) < math.inf:
            self._flew_at = now
        if self._zoom.active:
            self._zoom_on(now, hand, features, reading)
            return self._status(now, pose=reading.pose, features=features, anchor=anchor)
        seen = Pose.PINCH_INDEX if self._lasting.now else reading.pose
        self._hold_pose(now, seen, still=self._speed.update(now, hand, anchor) <= self._s.switch_max_speed)
        pose, held = self._hold.pose, self._hold.seconds(now)

        goal, progress = self._goal(now, pose)
        if goal is not None and progress >= 1.0:
            self._reach(now, goal)
            return self._status(now, pose=pose, features=features, anchor=anchor)
        if self._state is ControlState.MOUSE:
            self._mouse(now, pose, held, reading=reading, features=features, anchor=anchor)
        elif self._state is ControlState.SWIPE:
            self._hold_page(now, hand, anchor, features, reading)
        self._volume(now, pose)
        return self._status(now, pose=pose, progress=progress, goal=goal, features=features, anchor=anchor)

    def close(self) -> None:
        """Release any held button and let go of the mouse (called when tracking stops)."""
        self._zoom.end(self._last_seen)
        self._cursor.release_button()
        self._pointer.close()

    # -------------------------------------------------------------------------------------------- internals
    @property
    def _awake(self) -> bool:
        return self._state in (ControlState.MOUSE, ControlState.SWIPE)

    @property
    def _pinch_at_work(self) -> bool:
        """A drag, or going through a video: it ends when the fingers open, and not before."""
        if self._state is ControlState.MOUSE:
            return self._cursor.button is not None
        return self._touch is not None and self._touch.skips

    @property
    def _for_slides(self) -> bool:
        return self._s.swipes_for == "slides" or (self._s.swipes_for == "auto" and self.presenting)

    def _follow_requests(self) -> None:
        """What was asked for from outside: ``set_enabled`` and ``go_to``."""
        state, self._go_to = self._go_to, None
        if not self._requested_enabled.is_set():
            self._enter(ControlState.DISABLED)
            self._hold.clear()
            return
        if self._state is ControlState.DISABLED:
            self._enter(ControlState.SLEEPING)
        if state is not None and state is not self._state:
            self._enter(state)
            self._hold.used, self._hold.switched_at = True, None

    def _read(self, now: float, hand: Hand) -> tuple[HandFeatures, PoseReading]:
        features = hand_features(hand)
        reading = self._classifier.read(hand, features)
        if self._lasting.update(now, reading) and self._pinch_at_work:
            return still_pinched(features, reading)
        return features, reading

    def _hold_pose(self, now: float, seen: Pose, *, still: bool) -> None:
        if not still:
            self._fist_still_since = math.inf
        elif seen is Pose.FIST:
            self._fist_still_since = min(self._fist_still_since, now)
        moving_palm = self._awake and seen is Pose.OPEN_PALM and not still
        self._hold.update(now, Pose.NONE if moving_palm else seen)  # a moving palm doesn't count towards a switch
        if self.speaking and self._state is ControlState.MOUSE and self._hold.pose is Pose.OPEN_PALM:
            self._hold.used, self._hold.switched_at = True, None  # it rests, also a moment after the last word

    def _goal(self, now: float, pose: Pose) -> tuple[ControlState | SystemKey | None, float]:
        """What the held pose leads to, if anything, and how far it has come (it happens at 1)."""
        hold, s = self._hold, self._s

        def after(since: float, needed: float) -> float:
            return (now - since) / needed if needed > 0 else 1.0

        if pose is Pose.OPEN_PALM and hold.switched_at is not None:
            lead = min(_STAYING_S, s.sleep_hold_s / 2)
            return ControlState.SLEEPING, max(after(hold.switched_at + lead, s.sleep_hold_s - lead), 0.0)
        if hold.used:
            return None, 0.0
        if pose is Pose.OPEN_PALM:
            return _PALM_GOAL.get(self._state), after(hold.since, s.switch_hold_s if self._awake else s.wake_hold_s)
        if pose is Pose.FIST and self._awake:
            since = max(hold.since, self._fist_still_since, self._swiped_at + _FIST_AFTER_SWIPE_S)
            return SystemKey.MUTE, max(after(since, s.mute_hold_s), 0.0)
        return None, 0.0

    def _reach(self, now: float, goal: ControlState | SystemKey) -> None:
        """The pose was held long enough."""
        self._hold.used, self._hold.switched_at = True, None
        if isinstance(goal, SystemKey):
            self._press(now, goal)
            return
        if ControlState.SLEEPING not in (self._state, goal):
            self._hold.switched_at = now
        self._enter(goal)

    def _no_hand(self, now: float) -> ControlStatus:
        self._hold.clear()
        self._speed.clear()
        self._pace.clear()
        self._cursor.miss()
        self._pinch.miss()
        self._volume_at = None
        self._let_go(now)
        self._zoom.lose_hand(now)
        gone = now - self._last_seen
        if gone > _LOST_CURSOR_S:
            self._tap = None
        if gone > _LOST_S:
            self._cursor.lose_hand()
            self._pinch.reset()
        if self._state is ControlState.MOUSE and min(gone, now - self._spoke_at) > self._s.sleep_after_s:
            self._enter(ControlState.SLEEPING)
        return self._status(now)

    def _mouse(
        self, now: float, pose: Pose, held: float, *, reading: PoseReading, features: HandFeatures, anchor: Point
    ) -> None:
        seen = reading.pose
        if seen in STILL and (pose in STILL or self._lasting.long):
            self._cursor.hold_still(now, features, reading)  # a fist ends a drag; no click until the fingers open again
        elif seen in STILL or pose is Pose.TWO_FINGERS:
            self._cursor.miss()  # one frame named a still pose only pauses the cursor: the button stays
        if pose is Pose.TWO_FINGERS:
            # V sign: the page follows the hand's height, after ``scroll_start_s`` (the hand settling into the pose)
            if seen is pose and held >= self._s.scroll_start_s and self._scroll.drag(now, anchor[1]):
                self._show("Scrolling", now)
            return
        self._let_go(now)
        if seen in STILL:
            return
        self._cursor.update(now, features, anchor, reading, self._pace.now)
        if self._cursor.button is not None:
            self._scroll.stop()  # a click stops a page still scrolling, as a touch does
        if self._zoom.begins(now, self._cursor.pinch, self._other_hand):
            self._cursor.give_way()

    def _hold_page(self, now: float, hand: Hand, anchor: Point, features: HandFeatures, reading: PoseReading) -> None:
        """Swipe mode: an index pinch takes hold of the page and moves it; let go in a flick, it keeps scrolling, or
        changes track when flicked sideways."""
        x = anchor[0] if self._mirrored else 1.0 - anchor[0]
        where = (x * hand.aspect, anchor[1])
        looked = features.contact is not None
        if not fingers_meet(features) if looked else features.touch_index >= _TAP_OPEN:
            self._open_at = now
        if reading.pose in STILL:
            self._holds_still(now, where, features, reading)
            self._wait_for_tap(now, where)
            return
        held = self._pinch.update(now, features, reading, self._pace.now)
        if self._pinch.since == now:
            self._met = where
        if self._zoom.begins(now, self._pinch, self._other_hand):
            self._pinch.block()
            self._touch = self._tap = None
            self._scroll.stop()
            return
        if not held:
            if self._touch is not None and self._touch.is_tap(now) and not self._for_slides:
                self._tap = _Tap(now, where, self._touch.palm)
            self._let_go(now)
            self._wait_for_tap(now, where)
            return
        if self._touch is None:
            opened = now - self._open_at <= _TAP_OPEN_S
            again = self._skipped if self._skipped and now - self._touched_at <= _SKIP_MISSED_S else None
            lately = self._pinch.since >= max(now - _SKIP_MET_S, self._swiped_at)
            self._touch = again or _Touch(
                start=where,
                palm=palm_in_image(hand),
                now=where,
                began=now,
                met=self._met if lately else where,
                caught=self._scroll.coasting,
                opened=opened,
            )
            self._touch_began = now
            self._scroll.stop()
        touch = self._touch
        touch.now = where
        sideways, up_down = touch.travel()
        touch.farthest = max(touch.farthest, math.hypot(sideways, up_down))
        chance = reading.chance(Pose.PINCH_INDEX)
        touch.frames += 1
        touch.nearest = 0.0 if looked else min(touch.nearest, features.touch_index)
        named = reading.pose is Pose.PINCH_INDEX if chance is None else chance >= 0.5
        touch.sure += fingers_meet(features) if looked else named
        if touch.spent or self._skip(now, touch):
            return
        if not touch.scrolling and abs(up_down) > max(_TOUCH_SLOP, abs(sideways)):
            touch.scrolling = True
        if touch.scrolling and self._scroll.drag(now, anchor[1]):
            self._show("Scrolling", now)

    def _holds_still(self, now: float, where: Point, features: HandFeatures, reading: PoseReading) -> None:
        """Swipe mode, in a picture with a pose that holds no page, or with a pinch that looks like a fist."""
        long = self._lasting.long or self._hold.pose in STILL
        if self._lasting.now and self._pinch.touching and not self._scroll.dragging:
            self._pinch.wait(now)
            if long and self._touch is not None:
                self._touch.goes_on_from(where)
        elif long:
            self._pinch.watch(now, features, reading)
            self._let_go(now)
        else:
            self._pinch.miss()  # one frame named a still pose, as in mouse mode

    def _skip(self, now: float, touch: _Touch) -> bool:
        """Whether the pinch is pulled sideways to go on or back in the video."""
        if touch.seen_again is not None and not touch.skips and abs(touch.pull()[0]) < _SKIP_BEGINS_DOUBTFUL:
            touch.met, touch.seen_again = touch.seen_again, None
        sideways, up_down = touch.pull()
        touch.tallest = max(touch.tallest, abs(up_down))
        touch.calm_since = min(touch.calm_since, now) if self._pace.now <= _SKIP_CALM else math.inf
        if not touch.skips:
            if self._for_slides or touch.caught:
                return False
            if abs(sideways) < max(_SKIP_BEGINS, _FLICK_SIDEWAYS * touch.tallest):
                return False
            if now - touch.calm_since < _SKIP_CALM_S:
                return False
            touch.skips, touch.skips_at, touch.scrolling = True, now, False
            self._scroll.stop()
        if abs(sideways) < _SKIP_PAUSES:
            touch.skips_at = now
        elif now >= touch.skips_at:
            out = min(max((abs(sideways) - _SKIP_BEGINS) / (_SKIP_FARTHEST - _SKIP_BEGINS), 0.0), 1.0)
            touch.skips_at = now + _SKIP_EVERY_S + (_SKIP_FAST_S - _SKIP_EVERY_S) * out
            self._press(now, SystemKey.FORWARD if sideways > 0 else SystemKey.BACK)
        return True

    def _zoom_on(self, now: float, hand: Hand, features: HandFeatures, reading: PoseReading) -> None:
        """Both hands pinch: nothing else happens until one of them lets go."""
        pinch = self._cursor.pinch if self._state is ControlState.MOUSE else self._pinch
        if reading.pose not in STILL:
            pinch.update(now, features, reading, self._pace.now)
        self._hold.clear()
        self._volume_at = None
        zoomed = self._zoom.update(now, hand, reading.pose, pinch, self._other_hand)
        if zoomed:
            self._show("Zoom in" if zoomed > 0 else "Zoom out", now)
        if not self._zoom.active:
            self._touched_at = now  # the swipe model still sees the hand flying apart

    def _wait_for_tap(self, now: float, where: Point) -> None:
        """Play or pause once a quick pinch is sure: open again, and the hand hasn't set off."""
        tap = self._tap
        if tap is None:
            return
        tap.opened = tap.opened or now == self._open_at
        if math.dist(where, tap.where) > _TAP_LEAVES * tap.palm:
            self._tap = None
        elif now - tap.at >= _TAP_WAIT_S:
            self._tap = None
            rested = tap.at - self._flew_at > _TAP_AFTER_FLIGHT_S
            if tap.opened and rested and tap.at - self._swiped_at > _TAP_AFTER_SWIPE_S:
                self._press(now, SystemKey.PLAY_PAUSE)

    def _let_go(self, now: float) -> None:
        """The V sign or the pinch that held the page ended."""
        if self._scroll.dragging:
            self._scroll.release(now)
        if self._touch is None:
            return
        touch, self._touch = self._touch, None
        self._skipped = touch if touch.skips else None
        sideways, up_down = touch.travel()
        label = "swipe_right" if sideways > 0 else "swipe_left"
        goes_back = touch.began - self._swiped_at <= _FLICK_BACK_S and self._swiped in _TRACKS and label != self._swiped
        flicked = (
            not touch.scrolling
            and not touch.spent
            and not touch.skips
            and not goes_back
            and abs(sideways) > max(_FLICK_TRAVEL, _FLICK_SIDEWAYS * abs(up_down))
        )
        if flicked or touch.scrolling or touch.caught or touch.skips:
            # A pinch that did nothing, as when the thumb brushes the finger, holds no swipe back.
            self._touched_at = now
        if flicked:
            self._sideways(now, label)

    def _volume(self, now: float, pose: Pose) -> None:
        """Thumbs up or down held: one volume step after ``volume_hold_s``, then one every ``volume_repeat_s``."""
        key = _VOLUME.get(pose)
        if key is None or not self._awake:
            self._volume_at = None
            return
        if self._volume_at is None or self._volume_at[0] is not key:
            self._volume_at = (key, self._hold.since + self._s.volume_hold_s)
        if now >= self._volume_at[1]:
            self._press(now, key)
            self._volume_at = (key, max(self._volume_at[1] + self._s.volume_repeat_s, now))

    def _swipe_counts(self, now: float, swipe: Recognition) -> bool:
        """Not while a pinch holds the page, nor just after: that movement belongs to the pinch. Unless the swipe was
        there first: the finger bends for a flick, and meets the thumb on its way."""
        seen = now if swipe.seen_ms is None else swipe.seen_ms / 1000.0
        touch = self._touch
        if touch is None:
            first = swipe.label not in _TRACKS and seen <= self._touch_began
            if first:
                self._scroll.stop()
            return first or now - self._touched_at > _AFTER_TOUCH_S
        if swipe.label in _TRACKS:
            brushed = not touch.scrolling and not touch.caught and not touch.skips
            brushed = brushed and seen - touch.began <= _BRUSH_S
        else:
            brushed = seen - touch.began <= _BRUSH_UP_DOWN_S
        if brushed and not touch.spent:
            touch.spent, touch.scrolling = True, False
            self._scroll.stop()
        return touch.spent

    def _on_swipe(self, now: float, swipe: Recognition) -> None:
        self._swiped_at, self._swiped = now, swipe.label
        self._tap = None
        if swipe.label in _TRACKS:
            self._sideways(now, swipe.label)
        elif swipe.label in ("swipe_up", "swipe_down"):
            down = (swipe.label == "swipe_up") == self._s.natural_scroll  # natural: swipe up = scroll down
            key = SystemKey.NEXT_PAGE if down else SystemKey.PREVIOUS_PAGE
            if self._for_slides:
                self._press(now, key)
            else:
                self._pointer.scroll((-1 if down else 1) * self._s.swipe_notches * NOTCH)
                self._show(_ACTION_NAMES[key], now)

    def _sideways(self, now: float, swipe: str) -> None:
        """To the right is always the next one, as on a keyboard: the next track, or the next slide."""
        self._press(now, (_PAGES if self._for_slides else _TRACKS)[swipe])

    def _press(self, now: float, key: SystemKey) -> None:
        self._keys.tap(key)
        self._show(_ACTION_NAMES[key], now)

    def _show(self, action: str, now: float) -> None:
        self._action, self._action_at = action, now

    def _status(
        self,
        now: float,
        *,
        pose: Pose = Pose.NONE,
        progress: float = 0.0,
        goal: ControlState | SystemKey | None = None,
        features: HandFeatures | None = None,
        anchor: Point | None = None,
    ) -> ControlStatus:
        action = self._action if now - self._action_at <= ACTION_SHOWN_S else ""
        cursor = self._cursor.cursor if self._state is ControlState.MOUSE else None
        return ControlStatus(
            self._state, pose, progress, goal if progress > 0 else None, features, anchor, cursor,
            self._cursor.button, action, self._cursor.clicks, self._zoom.active, self._cursor.region_moved,
            self._for_slides,
        )  # fmt: skip

    def _enter(self, state: ControlState) -> None:
        if state is self._state:
            return
        self._zoom.end(self._last_seen)
        self._cursor.reset()
        self._pinch.reset()
        self._touch = self._skipped = self._tap = None
        self._touched_at = self._swiped_at = self._flew_at = -math.inf
        self._scroll.stop()
        self._volume_at = None
        self._speed.clear()
        self._pace.clear()
        if state is ControlState.SWIPE and self._swipes is not None:
            self._swipes.reset()
        self._state = state

    def _dominant(self, hands: tuple[Hand, ...]) -> Hand | None:
        return next((h for h in hands if h.handedness is self._s.dominant_hand), None)

    def _other(self, hands: tuple[Hand, ...]) -> Hand | None:
        return next((h for h in hands if h.handedness is not self._s.dominant_hand), None)
