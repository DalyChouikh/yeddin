"""Mouse mode's cursor and buttons: the hand moves the cursor, a thumb-index pinch holds the left button (click, or
drag while held), the thumb tapping the middle finger right-clicks as it leaves the finger. The modes, and when the
cursor is driven at all, are decided by ``yeddin.application.gesture_control``; whether the fingers touch, by
``yeddin.application.pinch``.

When the hand makes a pose that doesn't drive the cursor (a fist, a V sign…), ``hold_still`` releases any button and
a new click needs the fingers to open first: a fist folds the thumb over the index, which also looks like a pinch.

Where the cursor goes
- It follows the centre of the four knuckles. During a pinch that point moved ~14 screen px, against ~29 px for the
  index knuckle and ~155 px for the index fingertip, which is the finger doing the pinch.
- The hand's place in the active region is the cursor's place on the screen, smoothed (``PointFilter``). A hand that
  stays outside takes the region along (``yeddin.application.reach``). On top of it there is an offset, which makes
  the four behaviours below possible. It is paid back at ``CATCH_UP_RATE`` of the hand's own movement, only while the
  hand moves at a normal speed: a still hand never sees the cursor drift.
- Precision: a slow hand moves the cursor by less than a fast one (``precision``), as the pointer settings of a mouse
  do. One camera pixel is about 7 screen pixels. In a simulation of a trembling hand this helped on 16 px targets and
  cost time on larger ones, so the default is mild.
- No teleporting: after a pose that paused the cursor (scrolling moves the hand a long way), it goes on from where it
  was.

Where a click lands
- Click rollback: the hand still moves a little while the fingers close. When they have closed, the cursor goes back to
  where it was just before they started closing (the widest pinch within ``click_rollback_s``).
- A click stays a click: from the press until ``DOUBLE_CLICK_S`` after the release, the cursor is pinned there until
  the hand has moved ``drag_start``. Windows takes a press that moves 4 px for a drag, and a second press more than
  4 px away for a new click, so a trembling hand could neither click nor double-click reliably.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from yeddin.application.pinch import MiddleTap, PinchDetector
from yeddin.application.reach import Point, Reach, Region
from yeddin.core.settings import ControlSettings
from yeddin.domain.filters import PointFilter
from yeddin.domain.geometry import HandFeatures
from yeddin.domain.gestures import PoseReading
from yeddin.domain.hand import Hand, Handedness, Landmark
from yeddin.domain.ports import MouseButton, PointerOutput

#: The cursor closes the gap to the hand at this fraction of the hand's own movement.
CATCH_UP_RATE = 0.5
#: Hand speeds (screen heights per second) between which precision fades out: slow and careful, normal.
SLOW, NORMAL = 0.10, 0.80
#: After a release the cursor stays pinned this long at most, so the second press of a double click lands on the first
#: (Windows allows 500 ms between the two by default).
DOUBLE_CLICK_S = 0.5
TAP_STAYS = 0.1  # screen heights: a hand that moves farther while the thumb taps the middle finger isn't clicking
_KNUCKLES = (Landmark.INDEX_MCP, Landmark.MIDDLE_MCP, Landmark.RING_MCP, Landmark.PINKY_MCP)
_HISTORY = 64  # frames kept for click rollback (~2 s at 30 fps, more than any sensible rollback window)


@dataclass(frozen=True, slots=True)
class _Sample:
    t: float
    cursor: Point
    touch_index: float
    touch_middle: float

    def touch(self, button: MouseButton) -> float:
        return self.touch_index if button is MouseButton.LEFT else self.touch_middle


def knuckle_centre(hand: Hand) -> Point:
    """The steadiest point of the hand during pinches (image coordinates)."""
    x, y = hand.landmarks[list(_KNUCKLES), :2].mean(axis=0)
    return float(x), float(y)


def view_region(s: ControlSettings) -> Region:
    """The active region in the user's view (as in a mirror). Settings describe it for the right hand."""
    if s.dominant_hand is Handedness.RIGHT:
        return s.region_left, s.region_top, s.region_right, s.region_bottom
    return 1.0 - s.region_right, s.region_top, 1.0 - s.region_left, s.region_bottom


def region_in_image(s: ControlSettings, *, mirrored: bool) -> Region:
    """The active region as (left, top, right, bottom) fractions of the displayed image."""
    left, top, right, bottom = view_region(s)
    return (left, top, right, bottom) if mirrored else (1.0 - right, top, 1.0 - left, bottom)


def map_to_region(x: float, y: float, region: Region) -> Point:
    """Stretch ``region`` (view coordinates) to [0, 1] on both axes, clamping outside it."""
    left, top, right, bottom = region
    return _clamp((x - left) / (right - left)), _clamp((y - top) / (bottom - top))


def _clamp(v: float, top: float = 1.0) -> float:
    return min(max(v, 0.0), top)


class CursorControl:
    """Not thread-safe: call it from the tracking thread only.

    Inside, positions are in screen heights (x from 0 to the screen's aspect), so a distance or a speed means the same
    in every direction. ``cursor`` and the pointer output use 0..1 on both axes."""

    def __init__(
        self,
        settings: ControlSettings,
        pointer: PointerOutput,
        *,
        mirrored: bool,
        may_wait: Callable[[float, PinchDetector], bool] = lambda now, pinch: False,
    ) -> None:
        self._s = settings
        self.may_wait = may_wait
        self._pointer = pointer
        self._mirrored = mirrored
        self._aspect = pointer.aspect
        self._reach = Reach(view_region(settings), self._aspect)
        self._filter = PointFilter(settings.smoothing_min_cutoff, settings.smoothing_beta)
        self.pinch = PinchDetector(settings)
        self._tap = MiddleTap()
        self._button: MouseButton | None = None
        self._history: deque[_Sample] = deque(maxlen=_HISTORY)
        self._hand: Point | None = None  # last filtered hand position; None when it must be picked up again
        self._cursor: Point | None = None
        self._pinned_from: Point | None = None  # where the hand was when a click pinned the cursor
        self._waiting = False  # a pinch that may turn out to be half of a zoom
        self._released_at = -math.inf
        self.clicks = 0  # left clicks so far, without the drags

    @property
    def button(self) -> MouseButton | None:
        return self._button

    @property
    def cursor(self) -> Point | None:
        return None if self._cursor is None else self._normalised(self._cursor)

    @property
    def region_moved(self) -> Point:
        """How far the hand has taken the active region along, in image coordinates."""
        x, y = self._reach.moved
        return (x if self._mirrored else -x), y

    def update(
        self, now: float, features: HandFeatures, anchor: Point, reading: PoseReading, speed: float = 0.0
    ) -> Point:
        """Move the cursor with the hand and press or release buttons; returns the cursor position. ``speed`` is the
        hand's, in palm lengths per second. While ``may_wait`` says so, a pinch doesn't press yet."""
        cursor, velocity = self._follow(now, anchor)
        self._history.append(_Sample(now, cursor, features.touch_index, features.touch_middle))
        touched = self._tap.touching
        held: MouseButton | None = None
        if self.pinch.update(now, features, reading, speed):
            held = MouseButton.LEFT
            self._tap.reset()
        elif self._tap.update(now, features, reading, speed) and self._pinned_from is not None:
            held = MouseButton.RIGHT  # for this one frame; the hand has stayed where the tap began
        presses = held is MouseButton.LEFT and self._button is None and not self._waiting
        if presses or (self._tap.touching and not touched):
            cursor, velocity = self._rollback(now, held or MouseButton.RIGHT, cursor), (0.0, 0.0)
            self._pinned_from = self._hand
        self._cursor = cursor
        x, y = self._normalised(cursor)
        self._pointer.move_to(x, y, (velocity[0] / self._aspect, velocity[1]))
        if held is MouseButton.LEFT and self._button is None and self.may_wait(now, self.pinch):
            self._waiting, self._pinned_from = True, self._pinned_from or self._hand
            return x, y
        if self._waiting and held is None:
            held = MouseButton.LEFT  # it was a quick click after all: for this one frame
        self._waiting = False
        if self._button is not None and held is not self._button:
            clicked = self._button is MouseButton.LEFT and self._pinned_from is not None
            self.release_button()
            self._released_at = now
            self.clicks += clicked
            if self._pinned_from is not None:
                self._pinned_from = self._hand  # it was a click: leave room for a second one
        elif held is not None and self._button is None:
            self._pointer.press(held)
            self._button = held
            self._pinned_from = self._hand
        return x, y

    def hold_still(self, now: float, features: HandFeatures, reading: PoseReading) -> None:
        """The hand makes a pose that doesn't drive the cursor: release any button, and if the thumb touches a
        index (a fist folds it over it), no click until it has left it."""
        self.release_button()
        self.pinch.watch(now, features, reading)
        self._tap.reset()
        self.pause()

    def miss(self) -> None:
        """A frame that says nothing about the fingers: nothing moves, a held button stays held."""
        self.pinch.miss()
        self._tap.miss()

    def lose_hand(self) -> None:
        """The hand is gone for good: let go, also of the pinch, or it would press again as soon as it comes back."""
        self.release_button()
        self.pinch.reset()
        self._tap.reset()

    def give_way(self) -> None:
        """The pinch belongs to something else: it doesn't click, and the next one only after the fingers opened."""
        self.release_button()
        self.pinch.block()
        self._tap.reset()
        self.pause()

    def pause(self) -> None:
        """The hand does something else for now: the cursor stays, and later goes on from there."""
        self._hand = None
        self._pinned_from = None

    def reset(self) -> None:
        """Forget the hand (a change of mode): release any button and start over."""
        self.lose_hand()
        self._history.clear()
        self._filter.reset()
        self._hand = self._cursor = self._pinned_from = None
        self._released_at = -math.inf

    def release_button(self) -> None:
        self._waiting = False
        if self._button is not None:
            self._pointer.release(self._button)
            self._button = None

    # ------------------------------------------------------------------------------------------- the cursor
    def _normalised(self, p: Point) -> Point:
        return _clamp(p[0] / self._aspect), _clamp(p[1])

    def _follow(self, now: float, anchor: Point) -> tuple[Point, Point]:
        """The cursor for the hand's new place, and its velocity."""
        x = anchor[0] if self._mirrored else 1.0 - anchor[0]  # moving the hand right always moves the cursor right
        if self._hand is None:
            self._filter.reset()
            self._reach.let_go()
        hand, velocity = self._filter(self._reach.measure(x, anchor[1]), now)
        before, self._hand = self._hand, hand
        place = self._reach.follow(now, hand)
        if self._cursor is None:
            return place, (0.0, 0.0)
        if before is None or self._is_pinned(now, hand):
            return self._cursor, (0.0, 0.0)
        gain = self._gain(math.hypot(*velocity))
        moved = (hand[0] - before[0], hand[1] - before[1])
        cursor = (self._cursor[0] + gain * moved[0], self._cursor[1] + gain * moved[1])
        if self._button is None:
            cursor = self._catch_up(cursor, place, math.hypot(*moved), gain)
        cursor = (_clamp(cursor[0], self._aspect), _clamp(cursor[1]))
        return cursor, (gain * velocity[0], gain * velocity[1])

    def _gain(self, speed: float) -> float:
        """How far the cursor moves for the hand's movement: ``precision`` when slow, 1 at normal speed."""
        k = _clamp((speed - SLOW) / (NORMAL - SLOW))
        return self._s.precision + (1.0 - self._s.precision) * k * k * (3 - 2 * k)

    def _catch_up(self, cursor: Point, place: Point, moved: float, gain: float) -> Point:
        """Bring the cursor nearer to the hand's own place on the screen, out of sight in the hand's movement."""
        dx, dy = place[0] - cursor[0], place[1] - cursor[1]
        gap = math.hypot(dx, dy)
        if gap < 1e-9:
            return cursor
        full = 1.0 - self._s.precision
        share = min(CATCH_UP_RATE * moved * ((gain - self._s.precision) / full if full > 0 else 1.0) / gap, 1.0)
        return cursor[0] + dx * share, cursor[1] + dy * share

    def _is_pinned(self, now: float, hand: Point) -> bool:
        """After a press or a release, and while the thumb taps, the cursor waits for the hand to really move."""
        if self._pinned_from is None:
            return False
        tapping = self._tap.touching
        waited = self._button is None and not self._waiting and not tapping and now - self._released_at > DOUBLE_CLICK_S
        if waited or math.dist(hand, self._pinned_from) > (TAP_STAYS if tapping else self._s.drag_start):
            self._pinned_from = None
            return False
        return True

    def _rollback(self, now: float, button: MouseButton, cursor: Point) -> Point:
        """Where the user pointed just before the fingers started closing."""
        recent = [s for s in self._history if now - s.t <= self._s.click_rollback_s]
        return max(recent, key=lambda s: s.touch(button)).cursor if recent else cursor
