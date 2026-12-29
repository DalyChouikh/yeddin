"""What the recorder asks for, one thing after the other, and how far it has come. It knows no window and no camera.

Nobody stands beside the user, so it watches over itself: time only counts while Yeddin sees the hand, it says what is
wrong while it doesn't, and what was hardly done is asked for once more. How well Yeddin understands a gesture is never
shown: people would try until it works, and the file would show a Yeddin that is better than it is.
"""

from __future__ import annotations

import random
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import numpy as np

from yeddin.domain.geometry import palm_length
from yeddin.domain.hand import Hand, Handedness, Landmark
from yeddin.infrastructure.recordings import NO_SEGMENT, LabelKind, Segment

UNSEEN_MS, OTHER_HAND_MS = 2500, 1200  # as in Yeddin's own practice
STUCK_MS = 6000  # then the user may say that the hand is up
LOWERED_MS, LOWERING_MS = 700, 12_000
CHEER_MS = 900
GAP_MS = 200  # a longer pause between two pictures doesn't count as time with the hand in sight
LEAST_FLICKS = 3

RAISE, LIGHT = "Raise your hand so that the camera sees it.", "More light helps Yeddin see your hand."
AGAIN = "Keep flicking until the ring closes."
OPEN = "Open your hand, fingers spread."
LOWER = "Lower your hand"
OTHER = {Handedness.RIGHT: "Use your right hand.", Handedness.LEFT: "Use your left hand."}

#: Direction in the picture, which is mirrored: to the user's right is to the right.
WAYS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


@dataclass(frozen=True, slots=True)
class Task:
    segment: Segment  # its instruction is what the user reads, its seconds are with the hand in sight
    tip: str
    pose: str
    motion: str = ""  # of the drawn hand, see FlickingHand.qml
    limit_s: float = 45  # from the first moment on; then it goes on as it is
    lowered: bool = False  # begins with the hand down, unless it is the first
    asleep: bool = False  # what Yeddin would be
    way: str = ""  # of its flicks
    alone: bool = False  # goes on without a hand


def _wake(name: str, tip: str) -> Task:
    segment = Segment(name, "open_palm", LabelKind.POSE, 2.5, "Hold up an open hand")
    return Task(segment, tip, "open_palm", limit_s=25, lowered=True, asleep=True)


def _flicks(name: str, way: str, seconds: float) -> Task:
    words = f"Point, and flick {'to the ' if way in ('left', 'right') else ''}{way}"
    segment = Segment(name, f"flick_{way}", LabelKind.POSE, seconds, words)
    tip = "Quick and short, like turning a page. Again and again, until the ring closes."
    return Task(segment, tip, "point", way, way=way)


SITTING = (
    *(_wake(f"open_palm/{n}", "Spread your fingers, palm to the camera.") for n in (1, 2, 3)),
    Task(
        Segment("point/follow", "point", LabelKind.POSE, 16, "Point, and keep your fingertip on the dot"),
        "Only the index finger up. Move your whole hand.",
        "point",
    ),
    *(_flicks(f"flick_{way}", way, 14) for way in WAYS),
)
LYING = (
    *(_wake(f"open_palm/lying/{n}", "However it is comfortable.") for n in (1, 2, 3)),
    *(_flicks(f"flick_{way}/lying", way, 8) for way in WAYS),
)
ORDINARY = (
    Task(
        Segment("natural/ordinary", "natural", LabelKind.POSE, 600, "Now do something else at this computer"),
        "", "relaxed", limit_s=3600, asleep=True, alone=True,
    ),
)  # fmt: skip
SEGMENTS = tuple(task.segment for task in (*SITTING, *LYING, *ORDINARY))


def shuffled(tasks: Sequence[Task], chance: random.Random) -> list[Task]:
    """The flicks in another order for everyone: the first is the hardest, whichever it is."""
    flicks = [task for task in tasks if task.way]
    return [task for task in tasks if not task.way] + chance.sample(flicks, len(flicks))


def is_open(hand: Hand) -> bool:
    """Whether at least three fingers are stretched out, by their length alone and not by Yeddin's judgement: true for
    98 % of 1739 photos of strangers' open hands, for 1 % of recorded pointing hands and for no recorded fist."""
    away = np.linalg.norm(hand.world - hand.world[Landmark.WRIST], axis=1)
    return int(np.sum(away[_TIPS] > 1.1 * away[_MIDDLE_JOINTS])) >= 3


_TIPS = [Landmark.INDEX_TIP, Landmark.MIDDLE_TIP, Landmark.RING_TIP, Landmark.PINKY_TIP]
_MIDDLE_JOINTS = [Landmark.INDEX_PIP, Landmark.MIDDLE_PIP, Landmark.RING_PIP, Landmark.PINKY_PIP]


class Flicks:
    """Counts movements in one direction, by their size alone. It doesn't ask Yeddin, whose answer is what the file is
    to judge.

    On 312 swipes asked for one by one, by the two people of whom there are recordings, it counts 274 once, 6 not at all
    and 32 more than once. Some of those did move twice."""

    WITHIN_MS, FAR, BACK = 350, 0.7, 0.5  # in palm lengths, of the index finger's tip
    ARRIVES_MS = 200  # a hand that comes into the picture moves too

    def __init__(self, way: str) -> None:
        self._way = WAYS[way]
        self._path: deque[tuple[int, float]] = deque()
        self._came = self._last = -GAP_MS - 1
        self._farthest: float | None = None  # of the last flick, until the hand has come back from it
        self.count = 0

    def update(self, now: int, hand: Hand) -> None:
        points = hand.image_points()
        x, y = points[Landmark.INDEX_TIP, :2]
        along = float(x * self._way[0] + y * self._way[1]) / max(palm_length(points), 1e-6)
        if now - self._last > GAP_MS:
            self._came, self._farthest = now, None
            self._path.clear()
        self._last = now
        if now - self._came < self.ARRIVES_MS:
            return
        while self._path and now - self._path[0][0] > self.WITHIN_MS:
            self._path.popleft()
        self._path.append((now, along))
        if self._farthest is not None:
            self._farthest = max(self._farthest, along)
            if along > self._farthest - self.BACK:
                return
            self._farthest = None
            self._path = deque([(now, along)])
        if along - min(at for _, at in self._path) >= self.FAR:
            self._farthest = along
            self.count += 1


class _Phase(StrEnum):
    LOWER = "lower"
    DO = "do"
    CHEER = "cheer"
    OVER = "over"


@dataclass(frozen=True, slots=True)
class View:
    """What the window shows."""

    index: int
    count: int
    words: str
    tip: str
    pose: str
    motion: str
    value: float  # of the ring, 0..1
    left_s: int
    cheering: bool = False
    stuck: bool = False  # the hand isn't seen: the user may say that it is up
    warning: bool = False  # the tip says what is wrong
    name: str = ""


@dataclass(slots=True)
class _Notes:
    """How a task went, for the file."""

    seconds: float = 0.0
    seen: float = 0.0
    finished: bool = False
    said_hand_is_up: bool = False
    asked_again: bool = False
    flicks: int | None = None
    other_hand: float = 0.0
    not_open: float = 0.0  # seconds, where an open hand was asked for
    dark: bool = False


class Guide:
    """One part of the session. ``update`` is called with every picture."""

    def __init__(self, tasks: Sequence[Task], wanted: Handedness) -> None:
        self.tasks, self.wanted = tasks, wanted
        self.notes: dict[str, dict[str, Any]] = {}  # by the name of the task's segment
        self._index = -1
        self._phase = _Phase.DO
        self._now: int | None = None
        self._since: int | None = None  # the phase
        self._said_up = self._ended = False
        self._next(0)

    @property
    def task(self) -> Task:
        return self.tasks[min(self._index, len(self.tasks) - 1)]

    @property
    def over(self) -> bool:
        return self._phase is _Phase.OVER

    # ------------------------------------------------------------------------------ from the window, any thread
    def hand_is_up(self) -> None:
        """The user says so, and Yeddin doesn't see it: what the recorder is there to find out. It goes on."""
        self._said_up = True

    def end_here(self) -> None:
        self._ended = True

    # ------------------------------------------------------------------------------------------ with every picture
    def update(self, now: int, hands: Sequence[Hand], *, dark: bool = False) -> int:
        """The number of the segment (in SEGMENTS) that this picture belongs to."""
        step = 0 if self._now is None else min(now - self._now, GAP_MS)
        self._now = now
        hand = next((h for h in hands if h.handedness is self.wanted), None)
        if self._phase is _Phase.OVER:
            return NO_SEGMENT
        if self._since is None:
            self._since = self._unseen_since = self._mine_at = self._right_at = now
        if self._phase is _Phase.LOWER:
            self._lower(now, bool(hands))
            return NO_SEGMENT
        if self._phase is _Phase.CHEER:
            if now - self._since >= CHEER_MS:
                self._next(now)
            return NO_SEGMENT
        self._do(now, step, hand, other=bool(hands) and hand is None, dark=dark)
        return SEGMENTS.index(self.task.segment)

    def _next(self, now: int) -> None:
        self._index += 1
        self._since = now or None
        self._unseen_since = self._mine_at = self._right_at = now
        self._held = 0
        self._dark = self._said_up = False
        self._flicks = Flicks(self.task.way) if self.task.way else None
        self._its = _Notes()
        if self._index == len(self.tasks):
            self._phase = _Phase.OVER
        else:
            self._phase = _Phase.LOWER if self.task.lowered and self._index else _Phase.DO

    def _lower(self, now: int, seen: bool) -> None:
        assert self._since is not None  # noqa: S101 - update has set it
        if seen:
            self._unseen_since = now
        if now - self._unseen_since >= LOWERED_MS or now - self._since >= LOWERING_MS:
            self._phase = _Phase.DO
            self._since = self._unseen_since = self._mine_at = self._right_at = now

    def _do(self, now: int, step: int, hand: Hand | None, *, other: bool, dark: bool) -> None:
        assert self._since is not None  # noqa: S101 - update has set it
        task, its = self.task, self._its
        self._dark = dark
        its.seconds, its.dark = (now - self._since) / 1000, its.dark or dark
        if hand is not None or other:
            self._unseen_since = now
        if hand is not None or not other:
            self._mine_at = now
        shut = hand is not None and task.pose == "open_palm" and not is_open(hand)
        if shut:
            its.not_open += step / 1000
        else:
            self._right_at = now
        if hand is not None:
            its.seen += step / 1000
            if self._flicks is not None:
                self._flicks.update(now, hand)
        elif other:
            its.other_hand += step / 1000
        if (hand is not None and not shut) or task.alone:
            self._held += step
        if self._held >= task.segment.seconds * 1000:
            if self._flicks is not None and self._flicks.count < LEAST_FLICKS and not its.asked_again:
                its.asked_again, self._held = True, 0
                return
            its.finished = True
            self._end(now)
        elif self._said_up or self._ended or now - self._since >= task.limit_s * 1000:
            its.said_hand_is_up = self._said_up
            self._end(now)

    def _end(self, now: int) -> None:
        its = self._its
        its.flicks = self._flicks.count if self._flicks is not None else None
        self.notes[self.task.segment.name] = {
            name: round(value, 2) if isinstance(value := getattr(its, name), float) else value
            for name in _Notes.__slots__
        }
        if its.finished and not self.task.alone:
            self._phase, self._since = _Phase.CHEER, now
        else:
            self._next(now)

    # ------------------------------------------------------------------------------------------------- the window
    def view(self) -> View:
        task, now = self.task, self._now or 0
        doing = self._phase is _Phase.DO
        words, tip, warning = task.segment.instruction, task.tip, False
        unseen = now - self._unseen_since if doing else 0
        other = now - self._mine_at if doing else 0
        shut = now - self._right_at if doing else 0
        if self._phase is _Phase.LOWER:
            words, tip = LOWER, ""
        elif task.alone:
            pass
        elif unseen >= UNSEEN_MS:
            tip, warning = LIGHT if self._dark else RAISE, True
        elif other >= OTHER_HAND_MS:
            tip, warning = OTHER[self.wanted], True
        elif shut >= OTHER_HAND_MS:
            tip, warning = OPEN, True
        elif self._its.asked_again:
            tip = AGAIN
        whole = task.segment.seconds * 1000
        return View(
            index=min(self._index, len(self.tasks) - 1),
            count=len(self.tasks),
            words=words,
            tip=tip,
            pose="relaxed" if words == LOWER else task.pose,
            motion="" if words == LOWER else task.motion,
            value=1.0 if self._phase is _Phase.CHEER else min(self._held / whole, 1.0),
            left_s=max(0, round((whole - self._held) / 1000)),
            cheering=self._phase is _Phase.CHEER,
            stuck=doing and not task.alone and max(unseen, other, shut) >= STUCK_MS,
            warning=warning,
            name=task.segment.name,
        )
