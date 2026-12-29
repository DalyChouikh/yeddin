"""Swipes up and down: which of two ways, one after the other, is the flick?

A hand that flicks up has to come down again, and the other way round: every swipe is one of a pair of movements, and
the model sees a swipe in both. People differ in which comes first. Asked for one swipe, a hand flicks
and then comes back; scrolling on for minutes, the same person takes a run-up and then flicks, and rests at the end of
the flick, at the top for "next" and at the bottom for "previous" (docs/DIFFICULTIES.md, 2026-12-26). So where the hand
rests doesn't tell, and waiting for what follows makes every swipe late.

What does tell, in both habits, is the pace: the flick is the faster of the two, 1.5 times in the middle. One pair alone
can mislead, a row of them hardly. So this follows the ways the hand makes up and down, and keeps for each of four
habits how likely it is: flicking up or down, with a run-up first or coming back after. Three things speak for them:

- the pace of a way against the one before it, less so after a rest;
- its pace against the flicks and the other ways this hand made before;
- the pause before it: short between the two ways of a pair, long between two pairs.

The estimate is there before the next flick begins, so a swipe counts while the hand is still flying: as soon as this
way is likely enough the flick, and the model of movements sees a swipe in it, or saw one in its run-up. Only when the
habit isn't clear yet, as with the first swipe after a while, does a way wait for what follows.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[np.float64]

UP, DOWN = "swipe_up", "swipe_down"

# Distances are in palm lengths, paces in palm lengths per second.
_TURN = 0.18  # this far back ends a way
_STILL, _REST_MS = 0.12, 1000  # a hand that moves less than this for so long rests
_WAY = 0.35  # a shorter way is the hand trembling: nothing is learned from it
_LEAST = 0.32  # a swipe is longer
_JUMP, _JUMP_MS = 0.5, 70  # the tracker lost the hand's place for a frame or two: the way before goes on
_LOST_MS = 300  # after a hand lost for longer, a new way begins
_MIN_GAP_MS = 250  # between two swipes
_AGAIN_MS = 200

#: How much each witness says, in log odds. The recorded flicks were 1.5 times as fast as the way before them (sd 0.4 in
#: logarithms), the other ways 0.65 times.
_AGAINST, _NEAR_MS, _AFTER_REST = 2.5, 350, 0.3
_OWN = 1.5
_MOST = 3.0  # for both paces together: one way never decides alone
_USUAL_FLICK, _USUAL_OTHER, _SPREAD = 7.3, 4.7, 0.4  # the paces expected from a hand that hasn't shown its own yet
_LEARNS = 0.25
#: The pause before a way, in ms, and its spread in logarithms: before the flick and before the other way.
_PAUSES = {"run-up": ((190, 0.5), (430, 0.4)), "comes back": ((300, 0.7), (180, 0.35))}
_LEAST_SAID = -4.0
_OTHER_WAY, _OTHER_HABIT = 0.03, 0.03  # chance that these change from one way to the next
_FORGOTTEN_S = 10.0

_SURE = 1.0  # log odds from which a way counts while it is made
_FLICKED = 2.0  # and from which the one before it was the flick
_LIKELY = 0.5  # chance the model gives a swipe
_NAMED_MS = 200  # the model may name a way this long after its end
_NEXT_MS = 1000  # a way that begins later isn't the second one of a pair
#: In a row, the same movement again counts without the model, but not for longer than _ROW_MS after
#: the last one the model saw: one mistake went on for more than a minute (docs/DIFFICULTIES.md, 2026-12-29).
_ALIKE, _ALIKE_MS, _ALIKE_TRAVEL, _ALIKE_ASIDE, _ALIKE_PACE, _SWIPING_MS = 2.5, 2500, 0.5, 0.75, 0.6, 15000
_ROW_MS = 30000
#: What waits counts when nothing followed for this long, or the hand has come this far back (share of the way) and
#: slows down (share of its fastest).
_NOTHING_MS, _BACK, _SLOWING = 450, 0.6, 0.9

_TENTH_MS = 100
_MOST_FRAMES, _KEPT_FRAMES = 150, 100


@dataclass(frozen=True, slots=True)
class UpOrDown:
    """A swipe that has just been made."""

    label: str
    confidence: float  # the model's
    seen_ms: int  # when the model first saw it, or its run-up


class Way:
    """The hand going up, or down, until it turns."""

    def __init__(self, label: str, points: list[tuple[int, float, float]]) -> None:
        self.label = label
        self._sign = 1 if label == DOWN else -1
        self.t = [p[0] for p in points]
        self.at = [self._sign * p[1] for p in points]  # more is further
        self.aside = [p[2] for p in points]
        self.named, self.named_ms = 0.0, 0
        self.done = False  # it counted, or never will
        self.odds = 0.0  # that it was the flick, once it is over
        self.measure()

    def add(self, t_ms: int, down: float, aside: float) -> None:
        self.t.append(t_ms)
        self.at.append(self._sign * down)
        self.aside.append(aside)
        if len(self.t) > _MOST_FRAMES:  # at rest: the far past doesn't matter
            self.t, self.at, self.aside = self.t[-_KEPT_FRAMES:], self.at[-_KEPT_FRAMES:], self.aside[-_KEPT_FRAMES:]
        self.measure()

    def turned(self) -> list[tuple[int, float, float]]:
        """Ends the way where it was furthest; the points after that belong to the next one."""
        k = self._end
        after = [(self.t[i], self._sign * self.at[i], self.aside[i]) for i in range(k, len(self.t))]
        self.t, self.at, self.aside = self.t[: k + 1], self.at[: k + 1], self.aside[: k + 1]
        return after

    def rested(self, t_ms: int) -> bool:
        """Whether the hand has stayed where it is for so long that a movement from here is a new one."""
        lately = [a for t, a in zip(self.t, self.at, strict=True) if t_ms - t <= _REST_MS]
        return t_ms - self.t[0] > _REST_MS and max(lately) - min(lately) < _STILL

    def measure(self) -> None:
        at = np.array(self.at)
        self._end = k = int(at.argmax())
        self.travel = float(at[k] - at[0])
        self.back = float(at[k] - at[-1])
        self.pace = pace(np.array(self.t[: k + 1]), at[: k + 1])
        self.end_ms = self.t[k]
        self.there_ms = self.t[int((at >= at[0] + 0.9 * self.travel).argmax())]
        self.left_ms = self.t[int(np.flatnonzero(at[: k + 1] <= at[0] + 0.1 * self.travel)[-1])]
        self.straying = float(np.ptp(self.aside[: k + 1])) / max(self.travel, 1e-6)

    @property
    def slows(self) -> bool:
        lately = self.at[-1] - float(np.interp(self.t[-1] - _TENTH_MS, self.t, self.at))
        return lately * 1000 / _TENTH_MS < _SLOWING * self.pace


@dataclass(frozen=True, slots=True)
class _Learned:
    """What is known of the hand at ``ms``. ``habits``: log chances of [flicks up, down] x [run-up, comes back]."""

    habits: Array
    flick: float  # logarithms of the usual paces
    other: float
    ms: float


_NOTHING_KNOWN = _Learned(np.zeros((2, 2)), math.log(_USUAL_FLICK), math.log(_USUAL_OTHER), -math.inf)


class UpAndDown:
    """Feed it every frame; it returns a swipe up or down when one is being made."""

    def __init__(self, convinced: Callable[[Way, float], bool]) -> None:
        """``convinced(way, chance)``: whether the movement looks enough like a swipe for the chance the model gives."""
        self._convinced = convinced
        self.reset()

    def reset(self) -> None:
        self._seen: tuple[int, float, float] | None = None  # time and place in the image of the last frame with a hand
        self._down = self._aside = 0.0  # where the hand is, in palm lengths from where it was first seen
        self._start: list[tuple[int, float, float]] = []  # no way yet: the last places
        self._now: Way | None = None
        self._before: dict[str, Way] = {}  # the last way up and the last down
        self._older: Way | None = None  # the one that ``_now``'s predecessor replaced there
        self._known = self._knew = _NOTHING_KNOWN
        self._swiped: tuple[str, int] | None = None  # the last swipe and when
        self._vouched_ms = -math.inf  # the last one the model saw, or its run-up
        self._last_ms = -math.inf

    def spend(self, t_ms: int) -> None:
        """The ways being made belong to something else, as a swipe to the side: they never count."""
        for way in (self._now, *self._before.values()):
            if way is not None:
                way.done = True
        self._last_ms = t_ms

    def update(
        self, t_ms: int, place: tuple[float, float] | None, palm: float, up: float, down: float
    ) -> UpOrDown | None:
        """``place``: x and y in the image, in the same unit as ``palm``; None without a hand. ``up`` and ``down``: the
        chances the model gives those swipes now."""
        if place is not None:
            self._move(t_ms, *place, palm)
        elif self._seen is None or t_ms - self._seen[0] > _LOST_MS:
            return None
        for way in (self._now, *self._before.values()):
            chance = 0.0 if way is None else up if way.label == UP else down
            if way is not None and chance > max(way.named, _LIKELY) and t_ms - way.end_ms <= _NAMED_MS:
                way.named_ms = way.named_ms or t_ms
                way.named = chance
        way = None if self._now is None or t_ms - self._last_ms < _MIN_GAP_MS else self._flick(t_ms, self._now)
        if way is None:
            return None
        self.spend(t_ms)
        self._swiped = way.label, t_ms
        return UpOrDown(way.label, max(way.named, _LIKELY), way.named_ms or t_ms)

    # ----------------------------------------------------------------------------------------------- the ways
    def _move(self, t_ms: int, x: float, y: float, palm: float) -> None:
        if self._seen is None or t_ms - self._seen[0] > _LOST_MS:
            self._now, self._start = None, []
        else:  # step by step, so a hand that comes nearer doesn't seem to move
            self._aside += (x - self._seen[1]) / palm
            self._down += (y - self._seen[2]) / palm
        self._seen = t_ms, x, y
        if self._now is None:
            self._set_off(t_ms)
            return
        way = self._now
        way.add(t_ms, self._down, self._aside)
        if way.back > _TURN:
            after = way.turned()
            before = self._before.get(_opposite(way.label))
            if before is not None and before.end_ms == way.t[0] and _is_jump(way):
                self._rejoin(before, after)
                return
            if way.travel >= _WAY:
                self._learn(way)
                self._older, self._before[way.label] = self._before.get(way.label), way
            self._now = Way(_opposite(way.label), after)
        elif way.rested(t_ms):
            before = self._before.get(_opposite(way.label))
            if way.travel >= _WAY and before is not None and way.t[0] - before.end_ms < _NEXT_MS:  # else it is no pair
                self._learn(way)
                self._older, self._before[way.label] = self._before.get(way.label), way
            self._now, self._start = None, []

    def _set_off(self, t_ms: int) -> None:
        self._start = [p for p in self._start if t_ms - p[0] < 1500] + [(t_ms, self._down, self._aside)]
        down = np.array([p[1] for p in self._start])
        for label, first, far in ((DOWN, int(down.argmin()), 1), (UP, int(down.argmax()), -1)):
            if far * (down[-1] - down[first]) > _TURN:
                self._now = Way(label, self._start[first:])

    def _rejoin(self, before: Way, after: list[tuple[int, float, float]]) -> None:
        self._known = self._knew
        if self._older is None:
            del self._before[before.label]
        else:
            self._before[before.label] = self._older
        before.add(*after[-1])
        self._now = before

    # --------------------------------------------------------------------------------------------- the habits
    def _expected(self, t_ms: int) -> Array:
        """The habits' log chances for a way that begins now."""
        old = math.exp(-max(t_ms - self._known.ms, 0.0) / 1000 / _FORGOTTEN_S)
        chance = np.exp(old * (self._known.habits - self._known.habits.max()))
        chance /= chance.sum()
        stays = 1 - _OTHER_WAY - _OTHER_HABIT
        return np.asarray(np.log(stays * chance + _OTHER_WAY * chance[::-1] + _OTHER_HABIT * chance[:, ::-1]))

    def _said(self, way: Way) -> Array:
        """What this way, as far as it has come, says about the habits."""
        before = self._before.get(_opposite(way.label))
        log_pace = math.log(max(way.pace, 0.5))
        flick, other = self._known.flick, self._known.other
        faster = _OWN * (flick - other) / _SPREAD**2 * (log_pace - (flick + other) / 2)
        said, mine = np.zeros((2, 2)), int(way.label == DOWN)
        if before is not None and way.t[0] - before.end_ms < _FORGOTTEN_S * 1000:
            pause = min(max(way.left_ms - before.there_ms, 60), 2000)
            near = max(min(_NEAR_MS / pause, 1.0), _AFTER_REST)
            faster += _AGAINST * near * (log_pace - math.log(max(before.pace, 0.5)))
            for habit, (before_flick, before_other) in enumerate(_PAUSES.values()):
                said[mine, habit] = _fits(pause, *before_flick)
                said[1 - mine, habit] = _fits(pause, *before_other)
        faster = max(min(faster, _MOST), -_MOST)
        said[mine] += faster / 2
        said[1 - mine] -= faster / 2
        return said

    def _learn(self, way: Way) -> None:
        """A way is over."""
        self._knew = known = self._known
        habits = self._expected(way.t[0]) + self._said(way)
        way.odds = _odds(habits, way.label)
        usual, log_pace = [known.flick, known.other], math.log(max(way.pace, 0.5))
        sure = math.tanh(way.odds / 2)  # from -1, the other way, to 1, the flick
        k = 0 if sure > 0 else 1
        usual[k] += _LEARNS * abs(sure) * (log_pace - usual[k])
        self._known = _Learned(habits, usual[0], usual[1], way.end_ms)

    # ------------------------------------------------------------------------------------------- the decision
    def _flick(self, t_ms: int, way: Way) -> Way | None:
        """The way that is a swipe, as far as can be told now: the one being made, or the one before it."""
        before = self._before.get(_opposite(way.label))
        odds = _odds(self._expected(way.t[0]) + self._said(way), way.label)
        ready = way.travel >= _LEAST and not way.done and not self._goes_on(way)
        seen = self._is_seen(way)
        if before is not None and (
            before.done or self._goes_on(before) or way.t[0] - before.end_ms > _NEXT_MS or not self._is_seen(before)
        ):
            before = None  # it doesn't wait for this one
        if ready and odds > _SURE and (seen or before is not None):
            self._vouched_ms = t_ms
            return way
        if ready and odds > _ALIKE and self._is_alike(t_ms, way):
            return way
        if before is not None and odds < 0 and (before.odds > 0 or odds < -_FLICKED):
            came_back = way.travel > _BACK * before.travel and way.slows
            if came_back or t_ms - before.there_ms > 2 * _NOTHING_MS:
                self._vouched_ms = t_ms
                return before
        if ready and seen and odds > 0 and t_ms - way.there_ms > _NOTHING_MS:
            self._vouched_ms = t_ms
            return way
        return None

    def _goes_on(self, way: Way) -> bool:
        """Whether it is the rest of the flick that counted: the hand hasn't had the time to come back."""
        return self._swiped is not None and self._swiped[0] == way.label and way.t[0] - self._swiped[1] < _AGAIN_MS

    def _is_seen(self, way: Way) -> bool:
        return way.named >= _LIKELY and self._convinced(way, way.named)

    def _is_alike(self, t_ms: int, way: Way) -> bool:
        """Whether the hand, which has just been swiping this way, makes the last flick again."""
        last = self._before.get(way.label)
        if self._swiped is None or last is None:
            return False
        return (
            self._swiped[0] == way.label
            and t_ms - self._swiped[1] < (_SWIPING_MS if last.odds > _ALIKE else _ALIKE_MS)
            and t_ms - self._vouched_ms < _ROW_MS
            and way.t[0] - last.end_ms < _ALIKE_MS
            and way.travel >= _ALIKE_TRAVEL
            and way.straying < _ALIKE_ASIDE
            and way.pace >= _ALIKE_PACE * last.pace
        )


def _opposite(label: str) -> str:
    return UP if label == DOWN else DOWN


def _is_jump(way: Way) -> bool:
    return way.travel < _JUMP and way.end_ms - way.t[0] <= _JUMP_MS


def _odds(habits: Array, label: str) -> float:
    """Log odds that the hand flicks in the direction of ``label``, not the other way."""
    k = int(label == DOWN)
    return float(np.logaddexp(*habits[k]) - np.logaddexp(*habits[1 - k]))


def _fits(pause: float, usual: float, spread: float) -> float:
    return max(-(math.log(pause / usual) ** 2) / 2 / spread**2 - math.log(spread), _LEAST_SAID)


def pace(t_ms: np.ndarray, along: Array) -> float:
    """The fastest that ``along`` rises over a tenth of a second, per second. Between two pictures the hand is taken to
    move evenly."""
    if len(t_ms) < 2:
        return 0.0
    fine = np.arange(t_ms[0], max(t_ms[-1], t_ms[0] + _TENTH_MS + 10), 10.0)
    places = np.interp(fine, t_ms, along)
    steps = _TENTH_MS // 10
    return max(float((places[steps:] - places[:-steps]).max()), 0.0) * 1000 / _TENTH_MS
