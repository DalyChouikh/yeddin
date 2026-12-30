"""Swipes, decided by the movement as well as by the motion model.

The first rule (``gesture_recognition.SwipeDetector``) asked one thing, 95% from the model, and then switched parts of
itself off by the clock: no swipe for 0.8 s after a swipe, and no swipe the other way for 2 s, because the hand coming
back looks like one. Two things felt wrong. Swipes the model isn't sure of did nothing: 10 of the 17 misses in the
tests, all 7 of P2's in the last one, and most likely many of a person it never saw, since it learned from two. And up
then down, which is how anyone looks for something on a page, did nothing either (docs/DIFFICULTIES.md, 2026-12-09 and
2026-12-23).

This rule also looks at the stroke itself, in palm lengths, so the distance to the camera doesn't matter:

- **The less sure the model is, the more the movement must look like a swipe**: long, fast and straight
  (``_NEEDED``). At 95% the model alone decides, as before; under 50% nothing counts. A first version let a clear
  stroke count without the model: on recorded windows of free movement it saw a swipe in one of three.
- **Home** is where the hand last rested. A movement that starts away from home and goes towards it is the hand coming
  back, whether the swipe before it counted or not, and also when it began longer ago than a stroke is looked for. One
  that starts from home, or goes well past it, is a swipe, however soon. Going past it within ``_FAR_END_MS`` of a
  swipe the other way, the model must also be sure (``SURE``): a hand that flicks fast in a row often drops too far.
- **The faster way is the flick**, as for up and down: a stroke much slower than the one the other way just before it
  (``_SLOWER``) is the hand coming back, or swinging out for the next one. Someone who flicks in a row without ever
  resting has no home to come back to (docs/DIFFICULTIES.md, 2026-12-29).
- **A swipe takes the hand out, and home stays where it was** until the hand has come back, however long it rests out
  there. A stroke back from there is a swipe if it is about as fast as the one before it (``_AS_FAST``), so everyone is
  measured by their own pace, and there is home from then on (docs/DIFFICULTIES.md, 2026-12-30).
- **A stroke counts once.** The next swipe needs a new stroke, not a fixed wait.
- **A short stroke waits** ``_SETTLE_MS``: the hand dips a little before it goes up. If a longer stroke the other way
  follows at once, that one was the swipe.

A swipe up or down is decided by ``up_down.UpAndDown`` instead: the hand has to go both ways for each, so there the
question is which of the two was meant. Home and waiting say little about that; the pace does.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from yeddin.application.gesture_recognition import (
    DIRECTION,
    KNUCKLES,
    NONE,
    MotionStream,
    PoseGate,
    Recognition,
)
from yeddin.application.up_down import DOWN, UP, UpAndDown, Way
from yeddin.domain.geometry import palm_length
from yeddin.domain.hand import FloatArray, Hand, Landmark
from yeddin.domain.ports import GestureClassifier

CERTAIN = 0.95  # the model alone is enough from here
#: Under this, no movement is enough. It was 30% until 2026-12-26: with models that learned from one person, tested on
#: the other, that found 4 swipes more of 419, and 7 more that nobody asked for (docs/DIFFICULTIES.md).
LIKELY = 0.50
SURE = 0.70  # a swipe the other way soon after one that counted: the hand coming back too far looks much the same


@dataclass(frozen=True, slots=True)
class _Need:
    travel: float  # palm lengths
    speed: float  # palm lengths per second, at its fastest
    across: float  # movement across the stroke, as a share of its travel, at most


#: What a stroke must show at ``LIKELY``, and just under ``CERTAIN``; in between, in proportion. The knuckles travelled
#: 0.37-1.50 palm lengths in cued swipes (10th-90th percentile), 80% of them at 2.5 a second or more; the point
#: followed here includes the fingertip and moves about a third more.
_NEEDED = _Need(0.50, 2.5, 0.55), _Need(0.30, 1.4, 0.70)
_LEAST = 0.18  # palm lengths: less is no stroke, whatever the model says (often the last of one that counted)
_SHORT = 0.32  # palm lengths: a stroke shorter than this waits for what follows
_SETTLE_MS = 250
_MIN_GAP_MS = 250  # between two swipes
_STROKE_MS = 700  # a stroke is looked for this far back
_BACKLASH = 0.06  # palm lengths against the stroke's direction that don't end it (tracker noise)
_PAUSE_MS, _PAUSE = 130, 0.05  # a hand that moved less than _PAUSE palm lengths in this time ended its stroke
#: Home: the hand is at rest when it stayed within _REST palm lengths for _REST_MS. Away from home, where a stroke often
#: ends in a short rest before the hand comes back, it takes _SETTLED_MS, and _FAR_END_MS after a swipe that counted.
#: Where a swipe to the side took it, it takes _OUT_MS.
_REST, _REST_MS, _SETTLED_MS, _FAR_END_MS = 0.15, 400, 1000, 2000
_UNSEEN_MS = 150  # a hand that wasn't seen for longer than this in that time isn't known to have rested
_GONE_MS = 1000  # a hand lost for less, as in a fast swipe in dim light, comes back to the same home
_NEAR = 0.35  # palm lengths from home: a stroke that starts nearer than this starts from home
_FOLLOWED = [*KNUCKLES, Landmark.INDEX_TIP]  # a swipe's movement is measured on these
_PAST = 0.5  # coming back, the hand may overshoot home by this share of the way; beyond, it is a swipe
_SLOWER = 0.6  # share of the speed the other way just before; under it, a stroke isn't the flick
_OUT_MS = 30000
_AS_FAST = 0.7  # share of the speed of the swipe that took the hand out; from there on, a stroke back is a swipe


@dataclass(frozen=True, slots=True)
class _Stroke:
    """The movement being made along one direction; positions along it, in palm lengths."""

    start_ms: int
    end_ms: int
    start: float
    now: float
    travel: float
    speed: float
    across: float
    label: str
    origin: float  # where the movement began, also when that is longer ago than a stroke is looked for


@dataclass(slots=True)
class _Out:
    """The hand is where a swipe to the side took it."""

    label: str
    start_ms: int
    ms: int  # when it counted
    speed: float  # palm lengths per second, at its fastest
    far: float  # the furthest the hand got, along the swipe, in image heights
    back_ms: float = math.inf  # when it had come half the way back
    rests: FloatArray | None = None  # where it rested out there, as home


class StrokeSwipeDetector:
    """Feed it every frame; it returns a swipe when one has just been made. Same use as ``SwipeDetector``."""

    def __init__(self, model: GestureClassifier, *, mirrored: bool, gate: PoseGate | None = None) -> None:
        self._stream = MotionStream(model, mirrored=mirrored)
        self._gate = gate
        self._palms: deque[float] = deque(maxlen=30)
        self._up_down = UpAndDown(_is_swipe)
        self._clear()

    def _clear(self) -> None:
        self._home: FloatArray | None = None  # in image heights, so a hand coming nearer doesn't move it
        self._used_ms = -math.inf  # strokes that started before this have counted, or never will
        self._last_ms = -math.inf
        self._last_label = ""
        self._waiting: tuple[Recognition, _Stroke] | None = None
        self._out: _Out | None = None
        self._up_down.reset()

    def reset(self) -> None:
        self._stream.reset()
        self._palms.clear()
        if self._gate is not None:
            self._gate.reset()
        self._clear()

    def update(self, t_ms: int, hand: Hand | None) -> Recognition | None:
        """The frame at ``t_ms`` (increasing) with the tracked hand, or None when no hand was found."""
        probs = self._stream.push(t_ms, hand)
        if self._gate is not None:
            self._gate.update(t_ms, hand)
        if hand is not None:
            self._palms.append(palm_length(hand.landmarks * np.array((hand.aspect, 1.0, hand.aspect), np.float32)))
        if not self._palms:
            return None
        if hand is None and not self._seen_lately(t_ms):
            self._home = None  # it comes back from anywhere
        times, places = self._path()
        self._follow_out(t_ms, times, places)
        self._follow_home(t_ms, times, places)
        sure = None if hand is None or not _in_view(hand) else probs
        swipe = self._up_or_down(t_ms, hand, sure)
        if swipe is not None:
            return swipe
        named = None if sure is None else self._named(sure, t_ms, times, places)
        if self._waiting is not None:
            return self._settle(t_ms, named, *self._waiting)
        return None if named is None else self._begin(t_ms, *named)

    def _up_or_down(self, t_ms: int, hand: Hand | None, probs: FloatArray | None) -> Recognition | None:
        place = None
        if hand is not None:
            points = hand.landmarks[:, :2] * np.array((hand.aspect, 1.0), np.float32)
            x, y = (points[KNUCKLES].mean(axis=0) + points[Landmark.INDEX_TIP]) / 2
            place = float(x), float(y)
        up, down = (0.0 if probs is None else float(probs[self._stream.classes.index(c)]) for c in (UP, DOWN))
        swipe = self._up_down.update(t_ms, place, self._palm, up, down)
        if swipe is None or (self._gate is not None and not self._gate.held(t_ms)):
            return None
        return self._count(Recognition(swipe.label, swipe.confidence, swipe.seen_ms), t_ms)

    def _begin(self, t_ms: int, swipe: Recognition, stroke: _Stroke) -> Recognition | None:
        """A swipe is being made: it counts now, or once what follows it is known."""
        if self._gate is not None and not self._gate.held(t_ms):
            self._used_ms = t_ms  # a swipe-like movement made without holding a swipe pose first
        elif stroke.travel < _SHORT:
            self._waiting = swipe, stroke
        else:
            return self._count_side(swipe, stroke, t_ms)
        return None

    # ------------------------------------------------------------------------------------------- the decision
    def _named(
        self, probs: FloatArray, t_ms: int, times: np.ndarray, places: FloatArray
    ) -> tuple[Recognition, _Stroke] | None:
        """The swipe to the side being made now and its stroke, if the model and the movement are convincing."""
        if t_ms - self._last_ms < _MIN_GAP_MS:
            return None
        named = [(p, c) for c, p in zip(self._stream.classes, probs.tolist(), strict=True) if c != NONE]
        p, label = max(named)
        stroke = _stroke(label, times, places) if p >= LIKELY and label not in (UP, DOWN) else None
        if stroke is None:
            return None
        if stroke.start_ms < self._used_ms:
            self._used_ms = max(self._used_ms, stroke.end_ms)  # still the stroke that counted
            return None
        comes_back = stroke.speed < _SLOWER * _speed_before(stroke, times, places)
        if comes_back or not self._convincing(label, p, stroke, t_ms):
            return None
        return Recognition(label, p, t_ms), stroke

    def _convincing(self, label: str, p: float, stroke: _Stroke, t_ms: int) -> bool:
        if stroke.travel < _LEAST or (p < CERTAIN and not _looks_like_a_swipe(stroke, p)):
            return False
        away = self._from_home(label, stroke.origin)
        if away is None and p < CERTAIN:
            return False  # the hand has just come into the image and hasn't rested yet
        if away is None or away > -_NEAR:
            return True
        # It goes towards home: the hand coming back, unless it goes well past it. After a counted swipe, a stroke its
        # own way isn't the way back, even if the last way back went too far.
        lately = t_ms - self._last_ms < _FAR_END_MS
        if lately and label == self._last_label:
            return True
        if self._flicks_from(stroke) is not None:
            return True
        return stroke.now - stroke.origin > (1 + _PAST) * -away and (not lately or p >= SURE)

    def _count_side(self, swipe: Recognition, stroke: _Stroke, t_ms: int) -> Recognition:
        """Counts a swipe to the side, which takes the hand out."""
        rests = self._flicks_from(stroke)
        if rests is not None:
            self._home = rests
        self._out = _Out(swipe.label, stroke.start_ms, t_ms, stroke.speed, stroke.now * self._palm)
        return self._count(swipe, t_ms)

    def _flicks_from(self, stroke: _Stroke) -> FloatArray | None:
        """The place where the last swipe took the hand and it rested since, if ``stroke`` goes back from there about as
        fast as that swipe: a new one, not the hand coming back."""
        out = self._out
        if out is None or stroke.label == out.label or stroke.start_ms >= out.back_ms:
            return None
        return out.rests if stroke.speed >= _AS_FAST * out.speed else None

    def _count(self, swipe: Recognition, t_ms: int) -> Recognition:
        self._waiting = None
        self._up_down.spend(t_ms)
        self._used_ms = self._last_ms = t_ms
        self._last_label = swipe.label
        if self._gate is not None:
            self._gate.swiped(t_ms)
        return swipe

    def _settle(
        self, t_ms: int, named: tuple[Recognition, _Stroke] | None, swipe: Recognition, stroke: _Stroke
    ) -> Recognition | None:
        """A short stroke waits: a longer one the other way replaces it, a longer one its own way confirms it."""
        if named is not None and (named[0].label == swipe.label or named[1].travel > stroke.travel):
            if named[1].travel >= _SHORT:
                return self._count_side(*named, t_ms)
            if named[0].label == swipe.label:
                stroke = named[1]  # the same stroke, a little further
                self._waiting = swipe, stroke
        if t_ms - (swipe.seen_ms or 0) > _SETTLE_MS:
            return self._count_side(swipe, stroke, t_ms)
        return None

    # ---------------------------------------------------------------------------------------------- the hand
    def _path(self) -> tuple[np.ndarray, FloatArray]:
        """When the hand was seen and where it was: (n, 2) in palm lengths, x to the user's right, y down. The mean of
        the knuckles and the index fingertip, so a flick of the wrist counts as well as a move of the arm."""
        view = self._stream.view()
        seen = ~np.isnan(view[:, 0, 0])
        view = view[seen]
        places = (view[:, KNUCKLES, :2].mean(axis=1) + view[:, Landmark.INDEX_TIP, :2]) / 2
        return self._stream.times[seen], np.asarray(places / self._palm, np.float32)

    def _seen_lately(self, t_ms: int) -> bool:
        times = self._stream.times[~np.isnan(self._stream.points[:, 0, 0])]
        return bool(len(times)) and t_ms - int(times[-1]) < _GONE_MS

    def _follow_out(self, t_ms: int, times: np.ndarray, places: FloatArray) -> None:
        out = self._out
        if out is None or not len(times):
            return
        if self._home is None or t_ms - out.ms > _OUT_MS:
            self._out = None
            return
        axis, sign = DIRECTION[out.label]
        now, home = sign * float(places[-1, axis]) * self._palm, sign * float(self._home[axis])
        if t_ms - out.ms < _STROKE_MS:  # a swipe counts before it is at its fastest
            made = times >= out.start_ms
            out.speed = max(out.speed, float(_speeds(times[made], sign * places[made, axis]).max(initial=0.0)))
        out.far = max(out.far, now)
        if t_ms > out.ms and now - home < (out.far - home) / 2:
            out.back_ms = min(out.back_ms, t_ms)

    def _follow_home(self, t_ms: int, times: np.ndarray, places: FloatArray) -> None:
        if not len(times):
            return
        near = self._home is None or math.dist(places[-1], self._home / self._palm) < _NEAR
        if not near and t_ms - self._last_ms < _FAR_END_MS:
            return
        rest_ms = _REST_MS if near else _SETTLED_MS
        lately = np.flatnonzero(times >= t_ms - rest_ms)
        if t_ms - times[0] < rest_ms or len(lately) < 4 or np.diff(times[max(lately[0] - 1, 0) :]).max() > _UNSEEN_MS:
            return
        last = places[lately]
        if (last.max(axis=0) - last.min(axis=0)).max() < _REST:
            rests = np.asarray(last.mean(axis=0) * self._palm, np.float32)
            if not near and self._out is not None and self._out.back_ms == math.inf:
                self._out.rests = rests
            else:
                self._home = rests

    def _from_home(self, label: str, origin: float) -> float | None:
        """Where the movement began, along its direction, in palm lengths from home: below 0, it goes towards home."""
        if self._home is None:
            return None
        axis, sign = DIRECTION[label]
        return origin - sign * float(self._home[axis]) / self._palm

    @property
    def _palm(self) -> float:
        return float(np.median(self._palms))


def _looks_like_a_swipe(stroke: _Stroke, p: float) -> bool:
    return _is_enough(p, stroke.travel, stroke.speed, stroke.across / stroke.travel)


def _is_swipe(way: Way, p: float) -> bool:
    return _is_enough(p, way.travel, way.pace, way.straying)


def _is_enough(p: float, travel: float, speed: float, across: float) -> bool:
    """Whether a movement is enough like a swipe for a model that is ``p`` sure."""
    likely, certain = _NEEDED
    k = (p - LIKELY) / (CERTAIN - LIKELY)
    return p >= CERTAIN or (
        travel >= likely.travel + (certain.travel - likely.travel) * k
        and speed >= likely.speed + (certain.speed - likely.speed) * k
        and across <= likely.across + (certain.across - likely.across) * k
    )


def _in_view(hand: Hand) -> bool:
    """The part of the hand that is followed is in the image; beyond its edge, where it is can only be guessed. Not the
    whole hand: with the elbow on the desk the wrist is often under the lower edge, in up to 42% of the frames of the
    recorded swipes, and asking for all of it lost one swipe in six (docs/DIFFICULTIES.md, 2026-12-25)."""
    xy = hand.landmarks[_FOLLOWED, :2]
    return bool(xy.min() >= 0.0 and xy.max() <= 1.0)


def _stroke(label: str, times: np.ndarray, places: FloatArray) -> _Stroke | None:
    """The movement along ``label``'s direction that ends about now, from where the hand last paused or turned."""
    first = int(np.searchsorted(times, times[-1] - _STROKE_MS)) if len(times) else 0
    if len(times) - first < 3:
        return None
    axis, sign = DIRECTION[label]
    along = sign * places[:, axis]
    end = first + int(along[first:].argmax()) if along[first:].max() - along[-1] < _BACKLASH else len(along) - 1
    start = _began(times, along, end, first)
    if start == end:
        return None
    way = along[start : end + 1]
    other = places[start : end + 1, 1 - axis]
    return _Stroke(
        int(times[start]),
        int(times[end]),
        float(way[0]),
        float(way[-1]),
        float(way[-1] - way[0]),
        float(_speeds(times[start : end + 1], way).max()),
        float(other.max() - other.min()),
        label,
        float(along[_began(times, along, end, 0)]),
    )


def _speeds(times: np.ndarray, along: FloatArray) -> np.ndarray:
    """Palm lengths per second between the frames, over three of them where there are as many."""
    steps = np.diff(along) / np.maximum(np.diff(times), 1) * 1000
    return np.convolve(steps, np.ones(3) / 3, "valid") if len(steps) >= 3 else steps


def _speed_before(stroke: _Stroke, times: np.ndarray, places: FloatArray) -> float:
    """How fast the hand went the other way just before ``stroke``, at its fastest."""
    axis, sign = DIRECTION[stroke.label]
    before = (times <= stroke.start_ms) & (times >= stroke.start_ms - _STROKE_MS)
    return float(_speeds(times[before], -sign * places[before, axis]).max(initial=0.0))


def _began(times: np.ndarray, along: FloatArray, end: int, first: int) -> int:
    """The frame, not before ``first``, where the movement that ends at ``end`` began: going back from there, until the
    hand was at rest or going the other way."""
    start = end
    for k in range(end - 1, first - 1, -1):
        if along[k] > along[start] + _BACKLASH:
            break  # before this, the hand was going the other way
        later = int(np.searchsorted(times, times[k] + _PAUSE_MS))
        if along[end] - along[min(later, end)] > _BACKLASH and np.ptp(along[k : later + 1]) < _PAUSE:
            return later  # it was at rest here
        if along[k] < along[start]:
            start = k
    return start
