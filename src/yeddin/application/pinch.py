"""Is the thumb touching a fingertip? The decision behind every click and drag.

- **The left button** (``PinchDetector``) is held while the thumb and the index touch: a click, or a drag.
- **The right click** (``MiddleTap``) is a tap: the thumb touches the middle finger *and leaves it again*. A pointing
  hand rests its thumb there, in 48% of the frames of 30 people who point, so touching can't be the sign.

Whether thumb and index touch is seen in the camera's picture (``Hand.touch``). Each picture's answer moves a belief,
and the belief decides (``_Contact``). How far apart the two points measure can't: touching tips gave 0.14-0.30 palm
lengths, tips a few millimetres apart 0.16-0.39 (docs/DIFFICULTIES.md, 2026-12-26). But a click is a movement, and how
much nearer the tips come can be measured, because the view stays the same meanwhile: within 0.3 s, 0.17 or more before
98% of 121 real pinches, 0.15 at most before five clicks without a touch. For a click the hand must also be calm, and
the pose model mustn't rule a pinch out.

Recordings hold only the hand's points, and the right click has no picture of its own. There, two witnesses decide:
- the distance between the two fingertips in the image. It is precise when the hand is seen from the side, but in a
  hand that points at the camera the thumb and the index overlap in the image while they are far apart in depth;
- the trained pose model. It knows a pinch from a point at any angle, but names about one frame in twenty wrong.

So the distance that counts as touching depends on how likely the model finds that pinch: nearly nothing when it says
no, a generous one when it is sure. A click is also a movement (``_Closing``): the fingers were apart, they close, they
stay closed for a moment, and the hand doesn't fly meanwhile. False clicks were made at 9 palm lengths a second in the
middle, 95% of the real ones under 4. How far open fingers are depends on the view: 0.40-0.50 from the side, 0.30-0.35
from the front. So the button lets go by how much farther apart they are than they were; the hand's speed doesn't count,
or it would drop what is dragged.

Without a model (the rules used by the tools and some tests), the limit is ``pinch_on``.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from yeddin.core.settings import ControlSettings
from yeddin.domain.geometry import HandFeatures
from yeddin.domain.gestures import NO_PINCH, Pose, PoseReading


@dataclass(frozen=True, slots=True)
class _Limits:
    """The touch distance (palm lengths) allowed when the model says no, and when it is certain. In between, it grows
    with the model's chance to the power of ``slow``."""

    doubted: float
    certain: float
    slow: int

    def at(self, chance: float) -> float:
        return self.doubted + (self.certain - self.doubted) * chance**self.slow


_TOUCHES, _HOLDS = _Limits(0.05, NO_PINCH, 2), _Limits(0.14, 0.34, 1)
#: Under this distance the fingertips overlap in the image: whatever the model says, they haven't let go.
_CONTACT = 0.20
#: They have let go when, for two frames, they are this much farther apart than at their nearest. A pinch held longer is
#: a drag, and gets more room. The nearest point rises slowly, as the hand turns.
_OPENS, _DRAG_OPENS, _DRAG_S, _NEAREST_RISES = 0.13, 0.22, 0.5, 0.3  # palm lengths; seconds; palm lengths per second
_RELEASE_FRAMES = 2
_TOUCH_S = 0.06  # the fingers stay closed this long before it counts: three frames at 30 a second
#: Two are enough when the model is this sure and the hand this still: else 4 of 48 recorded pinches were missed.
_QUICK_S, _QUICK_SURE, _QUICK_STILL = 0.03, 0.8, 0.4
_CLOSING_S = 0.6  # and were apart at most this long before
_APART, _FAST = 0.30, 2.5  # palm lengths; palm lengths per second
#: A folded index is also what a hand makes that sinks into a loose fist, so there the hand must be calmer. In the
#: recorded pinches from the front it never did more than 1.16.
_FAST_FOLDED = 1.2
#: An index that hangs this far below its knuckle has been flicked down over the thumb; 98% of real pinches are above.
_HANGS = -0.3
_SURE, _SURE_S = 0.9, 0.4  # a pinch this sure for this long counts, also when it closed while the hand was flying

#: How the answers of single pictures become touching or not (``_Contact``): how often a second fingers meet or part,
#: (less often in a drag), how much a picture's answer weighs, and when it counts as touching, and as apart again.
_CHANGES, _DRAG_CHANGES, _WEIGHT, _MEET, _PART = 7.0, 2.0, 1.3, 0.9, 0.25
_LEAST = 0.02  # no single picture is surer than this
#: A click is a movement: the fingertips came nearer to each other by this much (palm lengths), within this time.
_CLOSES, _CLOSES_S = 0.17, 0.35
#: Once they have, a touch is so many times as likely as the picture alone says.
_LEAN = 1.35
#: Fingers that have opened as above are hardly seen to touch, unless the picture is very sure that they do.
_OPENED, _CERTAIN = 0.25, 0.8
#: A pinch that the model finds less likely than this is something else that touches, or no hand at all.
_POSSIBLE = 0.15
_LOST_S = 0.2  # a hand not seen for this long starts over

_TAP_APART, _TAP_TOUCH, _TAP_FAST = 0.42, 0.24, 2.0
_TAP_CHANCE = 0.5
_TAP_OPENS = 0.15  # palm lengths from the nearest point: the thumb has left the finger
_TAP_S = 1.5  # a thumb that stays longer is resting


class _Closing:
    """Fingers that were apart, touch, and stay so for a moment."""

    def __init__(self, apart: float) -> None:
        self._apart = apart
        self.reset()

    def reset(self) -> None:
        self._apart_at = self._since = -math.inf
        self._touching = False

    def miss(self) -> None:
        """A frame in which the fingers weren't looked at: what touched before it doesn't count on."""
        self._touching = False

    def open(self, now: float) -> None:
        """They have just let go."""
        self.reset()
        self._apart_at = now

    def update(self, now: float, distance: float, touches: bool, needs: float = _TOUCH_S) -> bool:
        if distance >= self._apart:
            self._apart_at = now
        if not touches:
            self._touching = False
            return False
        if not self._touching:
            self._touching, self._since = True, now
        return now - self._since >= needs and now - self._apart_at <= _CLOSING_S


class _Contact:
    """Do the fingertips touch, going by what all pictures so far showed? One picture is wrong now and then, and fingers
    rarely meet and part within a few pictures: so each answer moves a belief, and only a belief that is sure enough
    changes the state.

    How far apart they measure can't tell a touch, but that they open can: the view is the same just before."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._belief, self._at = 0.05, -math.inf
        self._nearest, self._since = math.inf, 0.0
        self.touching = False

    def wait(self, now: float) -> None:
        """A picture that tells nothing."""
        if now - self._at <= _LOST_S:
            self._at = now

    def update(self, now: float, seen: float, distance: float, *, closes: bool = False) -> bool:
        if now - self._at > _LOST_S:
            self.reset()
            self._at = now
        if closes:
            seen = _LEAN * seen / (_LEAN * seen + 1 - seen)
        drag = self.touching and now - self._since >= _DRAG_S
        if self.touching:
            self._nearest = min(distance, self._nearest + _NEAREST_RISES * (now - self._at))
            if distance > self._nearest + (_DRAG_OPENS if drag else _OPENS) and seen < _CERTAIN:
                seen = min(seen, _OPENED)
        changed = (1 - math.exp(-2 * (_DRAG_CHANGES if drag else _CHANGES) * (now - self._at))) / 2
        believed = self._belief * (1 - changed) + (1 - self._belief) * changed
        seen = min(max(seen, _LEAST), 1 - _LEAST)
        touch, apart = believed * seen**_WEIGHT, (1 - believed) * (1 - seen) ** _WEIGHT
        self._belief, self._at = touch / (touch + apart), now
        if not self.touching and self._belief > _MEET:
            self.touching, self._nearest, self._since = True, distance, now
        elif self.touching and self._belief < _PART:
            self.touching = False
        return self.touching


class PinchDetector:
    """The thumb and the index: held or not."""

    def __init__(self, settings: ControlSettings) -> None:
        self._on, self._gap = settings.pinch_on, settings.pinch_off - settings.pinch_on
        self._closing, self._contact = _Closing(_APART), _Contact()
        self._closed = self._blocked = False
        self._before: deque[tuple[float, float]] = deque()  # when, and how far apart they measured
        self._came = False  # they came nearer to each other for the touch that is seen
        self._opened = 0  # frames
        self._nearest = self._sure_since = math.inf
        self._open_at = self._seen_at = -math.inf
        self.since = -math.inf  # when the last touch began

    @property
    def held(self) -> bool:
        return self._closed and not self._blocked

    @property
    def touching(self) -> bool:
        """Whether the fingers touch, also where that is no click."""
        return self._closed or self._contact.touching

    def block(self) -> None:
        """This touch was for something else: it doesn't count until the fingers have opened."""
        self._blocked = self.touching

    def update(self, now: float, features: HandFeatures, reading: PoseReading, speed: float = 0.0) -> bool:
        """Whether the pinch is held in this frame; ``speed`` is the hand's, in palm lengths per second."""
        touched = self.touching
        held = self._update(now, features, reading, speed)
        if self.touching and not touched:
            self.since = now
        return held

    def _update(self, now: float, features: HandFeatures, reading: PoseReading, speed: float) -> bool:
        if features.contact is not None:
            self._see(now, features, _chance(features, reading), speed)
            return self.held
        touch, chance = features.touch_index, _chance(features, reading)
        if self._closed:
            self._nearest = min(touch, self._nearest + _NEAREST_RISES * (now - self._seen_at))
            room = _OPENS if now - self._open_at < _DRAG_S else _DRAG_OPENS
            opened = touch > max(_CONTACT, min(self._limit(_HOLDS, chance) + self._gap, self._nearest + room))
            self._opened = self._opened + 1 if opened else 0  # one bad frame doesn't drop what is dragged
            if self._opened >= _RELEASE_FRAMES:
                self._closed = self._blocked = False
                self._closing.open(now)
        else:
            sure = chance or 0.0
            touches = touch < self._limit(_TOUCHES, chance) and features.index_height > _HANGS
            if not touches or sure < _SURE:
                self._sure_since = now
            self._nearest = min(touch, self._nearest) if touches else math.inf
            calm = speed <= (_FAST_FOLDED if features.folded else _FAST)
            needs = _QUICK_S if sure >= _QUICK_SURE and speed <= _QUICK_STILL else _TOUCH_S
            # both are asked in every frame, because both remember
            closed = self._closing.update(now, touch, touches and calm, needs)
            self._closed, self._opened = closed or now - self._sure_since >= _SURE_S, 0
            self._open_at = now
        self._seen_at = now
        return self.held

    def _see(self, now: float, features: HandFeatures, chance: float | None, speed: float) -> None:
        """The picture shows whether they touch, so no distance has to be guessed. But that they come nearer can be
        measured: the view is the same meanwhile."""
        self._before.append((now, features.touch_index))
        while now - self._before[0][0] > _CLOSES_S:
            self._before.popleft()
        closes = max(d for _, d in self._before) - features.touch_index >= _CLOSES
        if not self._contact.update(now, features.contact or 0.0, features.touch_index, closes=closes):
            self._closed = self._blocked = self._came = False
            self._sure_since = now
            return
        self._came = self._came or closes
        if self._closed:
            return
        calm = speed <= (_FAST_FOLDED if features.folded else _FAST) and features.index_height > _HANGS
        possible = chance is None or chance >= _POSSIBLE
        self._closed = self._came and possible and (calm or now - self._sure_since >= _SURE_S)

    def watch(self, now: float, features: HandFeatures, reading: PoseReading) -> None:
        """A frame in a pose that never clicks (a fist also folds the thumb over the index): let go, and ignore the
        pinch until the fingers have opened."""
        self.update(now, features, reading)
        if features.contact is not None:
            self._closed = self._contact.touching
        elif features.touch_index < self._limit(_HOLDS, _chance(features, reading)):
            self._closed = True
        self._blocked = self._closed

    def miss(self) -> None:
        """A frame without an answer: no hand, or a pose that never clicks named once. What is held stays held."""
        self._closing.miss()

    def wait(self, now: float) -> None:
        """A frame in which the fingers can't be made out: what was believed before it still is."""
        self._closing.miss()
        self._contact.wait(now)
        self._seen_at = now

    def reset(self) -> None:
        self._closing.reset()
        self._contact.reset()
        self._before.clear()
        self._closed = self._blocked = self._came = False
        self._opened = 0
        self._nearest = self._sure_since = math.inf
        self._open_at = self._seen_at = self.since = -math.inf

    def _limit(self, limits: _Limits, chance: float | None) -> float:
        return self._on if chance is None else limits.at(chance)


class MiddleTap:
    """The thumb taps the middle finger: apart, touching, apart again."""

    def __init__(self) -> None:
        self._closing = _Closing(_TAP_APART)
        self._since: float | None = None
        self._nearest = math.inf

    @property
    def touching(self) -> bool:
        return self._since is not None

    def update(self, now: float, features: HandFeatures, reading: PoseReading, speed: float = 0.0) -> bool:
        """Whether a tap has just been made: true in the frame in which the thumb leaves the finger."""
        touch, chance = features.touch_middle, reading.chance(Pose.PINCH_MIDDLE)
        if self._since is None:
            likely = chance is None or chance >= _TAP_CHANCE
            if self._closing.update(now, touch, touch < _TAP_TOUCH and likely and speed <= _TAP_FAST):
                self._since, self._nearest = now, touch
            return False
        self._nearest = min(self._nearest, touch)
        if touch < self._nearest + _TAP_OPENS:
            return False
        tapped = now - self._since <= _TAP_S
        self.reset()
        self._closing.update(now, math.inf, touches=False)  # apart from here: a second tap can follow at once
        return tapped

    def miss(self) -> None:
        """A frame without an answer, as for ``PinchDetector``."""
        self._closing.miss()

    def reset(self) -> None:
        self._closing.reset()
        self._since = None
        self._nearest = math.inf


def _chance(features: HandFeatures, reading: PoseReading) -> float | None:
    """How likely the thumb touches the index. When it is nearer to the index than to the middle finger, a pinch the
    model gives to the middle finger is this one: in a drag with all fingers closed it often mixes them up."""
    chance = reading.chance(Pose.PINCH_INDEX)
    if chance is None or features.touch_index > features.touch_middle:
        return chance
    return min(1.0, chance + (reading.chance(Pose.PINCH_MIDDLE) or 0.0))
