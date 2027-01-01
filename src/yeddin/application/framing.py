"""Zooms in by itself on somebody far from the camera (docs/DIFFICULTIES.md, 2027-01-01).

The tracker finds a hand only when it covers enough of the picture it is given: two metres away, a third of them are
missed. A face is easier to find than a hand, and it says how far away somebody is. So while no hand is in use, Yeddin
looks for faces, and gives the tracker the part of the picture around the person.

- **Near the camera nothing changes:** within about 1.3 m the whole picture is used, exactly as without this.
- **While a hand is in use, the view follows its distance:** the farther away, the closer the view, a little with each
  picture. It closes in around the hand, which stays where it is in the view, and so does the cursor.
- **Only the person who woke Yeddin counts.** Of several far away, each is looked at in turn until one of them does.
- **The whole picture is still searched now and then**, for a hand close to the camera whose owner isn't in it.
- **Without a face** (under a blanket, seen from behind), parts of the picture are searched in turn while something
  moves in it, and the view is set around the hand that is found.

What the preview shows follows the view gently. What the tracker gets changes at once.
"""

from __future__ import annotations

import itertools
import math
from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

import numpy as np

from yeddin.domain.geometry import knuckle_centre, palm_length, seen_size
from yeddin.domain.hand import Hand, Handedness
from yeddin.domain.ports import Face, FaceFinder, ImageArray

#: How much is shown around somebody, in widths of their face: 1.2 m, as much as sitting a metre away.
_AROUND = 8.0
#: The view begins half a face below the face's middle: that is where a raised hand is.
_BELOW = 0.5
#: The zoom begins where that is less than this share of the whole picture, and ends where it is more than this.
_BEGINS, _ENDS = 0.85, 0.95
_TOO_FAR = 0.1  # a face this small (its view, as a share of the picture) is a picture on the wall
#: Another view only for a good reason: this much larger or smaller, or its middle this far off (in widths).
_LARGER, _ASIDE = 1.15, 0.12
#: How often faces are looked for: to be sure of a new one, while something moves, and while nothing does.
_FIRST_MS, _MOVING_MS, _STILL_MS = 100, 330, 2000
_SAMPLES, _SETTLED = 5, 3  # where somebody is: the middle one of the last looks, once there are enough
_MISSED, _MISTAKEN = 8, 2  # looks without a face, and its owner has gone; or it was none
_KEEPS_MS = 10_000  # the view stays where somebody's face was last seen, for this long
_NEAR_ENOUGH = 0.5  # people with a face at least this large, compared with the largest, take turns
_TURN_MS, _HAND_TURN_MS, _MOST = 1000, 3000, 3  # each one's turn without and with a hand, and how many people
_REACH = 5.0  # a hand is at most this far from the face of its owner, in widths of it
_LOST_MS = 300  # a hand gone for less than this hasn't left
_FORGETS_MS = 3000  # after this long without a hand, a view set around one is given up
#: Around a hand without a face: as large as it is for somebody near, in the place from where it reaches everything.
_PALM, _HAND_AT = 0.105, (0.325, 0.44)  # the palm's share of the view's height; where a right hand is, not in a mirror
_LARGE_HAND = 0.085  # this much of the whole picture's height is near enough
_GLIDE_MS = 160.0
#: Around a hand in use, the view shows this many metres of the room's height, as it does for somebody a metre away.
#: That begins and ends at these shares of the whole picture: 3 of 110 people who sat near ever had a hand that far.
_METRES, _USED_BEGINS, _USED_ENDS = 0.7, 0.66, 0.78
#: Only as far as the hand's distance asked for it all through this long, and no faster than this (it is a logarithm).
_AGREE_MS, _PER_S, _PICTURE_MS = 500, 0.6, 70
_STARTS, _STOPS = 0.05, 0.01  # not for less than this, and then until it is there
#: A hand this near to the view's edge takes the view along.
_EDGE = 0.07
#: Somebody who comes nearer may end up with a view that reaches beyond the picture. It gets back as a small share of
#: what the hand moves: the cursor then goes a little less or more far than the hand, and never by itself.
_BACK = 0.15
#: While there has been no hand for a while, one picture of so many is searched.
IDLE_EVERY = 3


@dataclass(frozen=True, slots=True)
class View:
    """A part of the camera's picture, in fractions of its width and height."""

    left: float = 0.0
    top: float = 0.0
    width: float = 1.0
    height: float = 1.0

    def cut(self, frame: ImageArray) -> ImageArray:
        left, top, right, bottom = self._pixels(frame)
        return frame[top:bottom, left:right]

    def cut_of(self, frame: ImageArray) -> View:
        """What ``cut`` really gives: whole pixels, and only what is in the picture."""
        (height, width), (left, top, right, bottom) = frame.shape[:2], self._pixels(frame)
        return View(left / width, top / height, (right - left) / width, (bottom - top) / height)

    def _pixels(self, frame: ImageArray) -> tuple[int, int, int, int]:
        height, width = frame.shape[:2]
        left = min(max(round(self.left * width), 0), width - 1)
        top = min(max(round(self.top * height), 0), height - 1)
        right = min(max(round((self.left + self.width) * width), left + 1), width)
        bottom = min(max(round((self.top + self.height) * height), top + 1), height)
        return left, top, right, bottom

    def within(self, other: View) -> View:
        """The same view, in fractions of ``other``."""
        return View(
            (self.left - other.left) / other.width, (self.top - other.top) / other.height,
            self.width / other.width, self.height / other.height,
        )  # fmt: skip

    def out_of(self, other: View) -> View:
        """The other way round: this view is in fractions of ``other``."""
        return View(
            other.left + self.left * other.width, other.top + self.top * other.height,
            self.width * other.width, self.height * other.height,
        )  # fmt: skip

    def flipped(self) -> View:
        """The same view in the picture's mirror image."""
        return View(1 - self.left - self.width, self.top, self.width, self.height)

    @property
    def middle(self) -> tuple[float, float]:
        return self.left + self.width / 2, self.top + self.height / 2

    def differs(self, other: View) -> bool:
        (x, y), (a, b) = self.middle, other.middle
        return (
            max(self.width / other.width, other.width / self.width) > _LARGER
            or abs(x - a) > _ASIDE * other.width
            or abs(y - b) > _ASIDE * other.height
        )

    def towards(self, other: View, share: float) -> View:
        """On the way to ``other``, and there when it is nearly reached."""
        here, there = (np.array((v.left, v.top, v.width, v.height)) for v in (self, other))
        if np.abs(there - here).max() < 0.002:
            return other
        return View(*(here + (there - here) * share).tolist())


WHOLE = View()


def _around(x: float, y: float, width: float, height: float) -> View:
    """Of this size, with its middle as near to (x, y) as the picture allows."""
    return View(min(max(x - width / 2, 0.0), 1 - width), min(max(y - height / 2, 0.0), 1 - height), width, height)


@dataclass(slots=True, eq=False)
class _Person:
    looks: list[Face] = field(default_factory=list)
    missed: int = 0
    framed: bool = False  # the view is around this one: it takes a little more to end that than to begin it

    def see(self, face: Face) -> None:
        self.looks = [*self.looks, face][-_SAMPLES:]
        self.missed = 0

    @property
    def face(self) -> Face:
        rows = np.median([(f.left, f.top, f.width, f.height) for f in self.looks], axis=0)
        return Face(*rows.tolist())

    @property
    def at(self) -> tuple[float, float]:
        f = self.face
        return f.left + f.width / 2, f.top + f.height / 2

    @property
    def settled(self) -> bool:
        return len(self.looks) >= _SETTLED


class Still:
    """The middle of the picture, ``zoom`` times closer, whatever happens. Used like ``Framing``."""

    aspect = 0.0

    def __init__(self, zoom: float = 1.0) -> None:
        self._view = View((1 - 1 / zoom) / 2, (1 - 1 / zoom) / 2, 1 / zoom, 1 / zoom) if zoom > 1 else WHOLE
        self._pictures = 0

    def look(self, now: int, frame: ImageArray, *, idle: bool, awake: bool) -> View | None:
        self._pictures = (self._pictures + 1) % IDLE_EVERY if idle else 0
        return self._view if self._pictures == 0 else None

    def saw(self, now: int, view: View, hands: Sequence[Hand], wanted: Handedness, *, awake: bool) -> None:
        pass

    def show(self, now: int) -> View:
        return self._view

    @property
    def closeness(self) -> float:
        return 1.0


class _Motion:
    """Whether anything moves. An empty room isn't worth the work."""

    _EVERY_MS, _BLOCK, _ENOUGH, _LASTS_MS = 200, 4, 5.0, 2000

    def __init__(self) -> None:
        self._before: np.ndarray | None = None
        self._looked = self._moved = -math.inf

    def update(self, now: int, frame: ImageArray) -> bool:
        if now - self._looked >= self._EVERY_MS:
            self._looked = now
            step = max(frame.shape[1] // 80, 1)
            grey = frame[::step, ::step].mean(axis=2)
            b = self._BLOCK
            rows, columns = grey.shape[0] // b, grey.shape[1] // b
            blocks = grey[: rows * b, : columns * b].reshape(rows, b, columns, b).mean(axis=(1, 3))
            before, self._before = self._before, blocks
            if before is None or before.shape != blocks.shape or np.abs(blocks - before).max(initial=0) > self._ENOUGH:
                self._moved = now
        return now - self._moved < self._LASTS_MS


class Framing:
    """Chooses what the tracker sees. For each picture: ``look``, and then ``saw`` with the hands found there.

    ``wanted`` is the hand that moves the mouse, ``awake`` whether a hand must not be disturbed: Yeddin is awake, or the
    hand is waking it. ``idle``: there has been no hand for a while, and only some pictures are worth a search."""

    def __init__(self, finder: FaceFinder, *, mirrored: bool, aspect: float = 0.0) -> None:
        self._finder, self._mirrored = finder, mirrored
        self._motion = _Motion()
        self._size = (0, 0)
        self.aspect = aspect  # the whole view's: it stays the same when the camera gives other pictures
        self.whole = self.shown = WHOLE
        self._shown_at: int | None = None
        self._people: list[_Person] = []
        self._owner: _Person | None = None  # of the hand that was seen last
        self._main = WHOLE  # the view that is searched most
        self._kept: tuple[View, int] | None = None  # the last one that wasn't the whole, and until when it lasts
        self._held: View | None = None  # where a hand is
        self._held_at = -_FORGETS_MS
        self._asked: deque[tuple[int, float]] = deque()  # by the distance of the hand in use: shares of the whole view
        self._closing = False  # whether the view is on its way to that
        self._hand_was: tuple[float, float] | None = None
        self._looked_at: int | None = None  # for faces
        self._turn, self._turn_at = 0, 0
        self._pictures = 0
        self._parts: Iterator[View] = iter(())

    def look(self, now: int, frame: ImageArray, *, idle: bool, awake: bool) -> View | None:
        """What to search in this picture, or None for nothing."""
        self._measure(frame)
        here = self._held is not None and now - self._held_at <= _LOST_MS
        if here and awake:
            return self._held
        moving = self._motion.update(now, frame)
        if self._held is not None and not here:
            self._lose_hand(now)
        self._find_people(now, frame, moving=moving)
        if self._held is not None:
            return self._held
        if not awake and now - self._held_at > _FORGETS_MS:
            self._owner = None
        self._main = self._choose(now)
        self._pictures = (self._pictures + 1) % IDLE_EVERY if idle else 0
        if self._pictures == 0:
            return self._main
        if self._pictures == 1 and moving:
            if self._main != self.whole:
                return self.whole
            if not self._people:
                return self._next_part()
        return None

    def saw(self, now: int, view: View, hands: Sequence[Hand], wanted: Handedness, *, awake: bool) -> None:
        """These hands were in ``view``."""
        if not hands:
            return
        self._held, self._held_at = view, now
        if awake:
            # two hands zoom with the distance between them, so nothing else may change it
            used = [h for h in hands if h.handedness is wanted] if len(hands) == 1 else []
            self._held = self._follow(now, view, used[0]) if used else self._rest(view)
            return
        self._held = self._rest(self._inside(view))
        hand = next((h for h in hands if h.handedness is wanted), hands[0])
        x, y, palm = self._place(hand, view)
        self._owner = self._nearest(x, y)
        if len(self._in_turn()) > 1 and now - self._turn_at > _HAND_TURN_MS:
            self._turn, self._turn_at = self._turn + 1, now  # a hand that only lies there doesn't keep the others out
            self._held = self._owner = None
        elif (best := self._best(x, y, palm, wanted)).differs(view):
            self._held = best

    def show(self, now: int) -> View:
        """What the preview shows of this picture: on its way to what matters."""
        aim = self._inside(self._held or self._main)
        if self._held is None and self._owner is None and len(people := self._in_turn()) > 1:
            aim = self._together([self._window(p) or self.whole for p in people])
        before, self._shown_at = self._shown_at, now
        share = 1.0 if before is None else 1.0 - math.exp(-(now - before) / _GLIDE_MS)
        self.shown = self.shown.towards(aim, share)
        return self.shown

    @property
    def closeness(self) -> float:
        """How much closer the view is than the whole picture: 2 shows half of its width."""
        return self.whole.width / (self._held or self._main).width

    # ------------------------------------------------------------------------------------------------ internals
    def _measure(self, frame: ImageArray) -> None:
        height, width = frame.shape[:2]
        if (width, height) == self._size:
            return
        self._size = width, height
        self.aspect = self.aspect or width / height
        across, down = min(self.aspect * height / width, 1.0), min(width / height / self.aspect, 1.0)
        before, self.whole = self.whole, View((1 - across) / 2, (1 - down) / 2, across, down)

        def moved(view: View) -> View:
            return view.within(before).out_of(self.whole)

        self._people, self._owner, self._held, self._looked_at = [], None, None, None
        self.shown, self._main = moved(self.shown), moved(self._main)
        if self._kept is not None:
            self._kept = moved(self._kept[0]), self._kept[1]

    def _rest(self, view: View) -> View:
        """No hand to follow: the view stays."""
        self._asked.clear()
        self._closing, self._hand_was = False, None
        return view

    def _follow(self, now: int, view: View, hand: Hand) -> View:
        """The view for the next picture, as the distance of the hand in use asks for."""
        x, y = knuckle_centre(hand)
        x = 1 - x if self._mirrored else x
        here = view.left + x * view.width, view.top + y * view.height
        before, self._hand_was = self._hand_was or here, here
        share = self._share(now, view, hand)
        clear = self._inside(view) is view and min(x, y) >= _EDGE and max(x, y) <= 1 - _EDGE
        if share == view.width / self.whole.width and (clear or view == self.whole):
            return view
        width, height = self.whole.width * share, self.whole.height * share
        moved = _BACK * math.hypot(here[0] - before[0], here[1] - before[1])
        at = (x, y), (width, height), (self.whole.left, self.whole.top)
        left, top = (self._edge(here[k], at[0][k], at[1][k], at[2][k], moved, whole=share == 1) for k in (0, 1))
        nearly = share == 1 and max(abs(left - self.whole.left), abs(top - self.whole.top)) < 1e-4
        return self.whole if nearly else View(left, top, width, height)

    def _edge(self, here: float, at: float, size: float, whole_at: float, moved: float, *, whole: bool) -> float:
        """Where the view begins, along one axis: the hand stays ``at`` the same place in it."""
        least, most = (whole_at, whole_at) if whole else (0.0, 1 - size)
        begins = here - at * size
        along = here - min(max(at, _EDGE), 1 - _EDGE) * size  # the hand takes it along, as far as the picture goes
        if least <= begins <= most:
            return min(max(along, least), most)
        allowed = min(max(begins, least), most)
        return begins + math.copysign(min(abs(allowed - begins), moved), allowed - begins)

    def _share(self, now: int, view: View, hand: Hand) -> float:
        """How much of the whole picture the next view shows, 0 to 1."""
        share = view.width / self.whole.width
        before = self._asked[-1][0] if self._asked else now
        self._asked.append((now, max(seen_size(hand) * _METRES * view.height / self.whole.height, _TOO_FAR)))
        if now - self._asked[0][0] < _AGREE_MS:
            return share
        while now - self._asked[0][0] > _AGREE_MS and now - self._asked[1][0] >= _AGREE_MS:
            self._asked.popleft()
        least, most = min(a for _, a in self._asked), max(a for _, a in self._asked)
        if share >= 1 and most >= _USED_BEGINS:
            return share
        to = min(max(share, least), most)
        to = 1.0 if to >= _USED_ENDS else to
        away = math.log(to / share)
        self._closing = abs(away) > (0.0 if to == 1 else _STOPS if self._closing else _STARTS)
        step = _PER_S * min(now - before, _PICTURE_MS) / 1000
        if not self._closing or step <= 0:
            return share
        return to if abs(away) <= step else share * math.exp(math.copysign(step, away))

    def _inside(self, view: View) -> View:
        """As much of it as the picture has."""
        if view.left >= 0 and view.top >= 0 and view.left + view.width <= 1 and view.top + view.height <= 1:
            return view
        return self.whole if view.width >= self.whole.width else _around(*view.middle, view.width, view.height)

    def _shape(self, width: float) -> tuple[float, float]:
        """A view this wide, with its height."""
        return width, width * self.whole.height / self.whole.width

    def _window(self, person: _Person) -> View | None:
        """What to see of somebody, or None if they are near enough for the whole picture."""
        face = person.face
        width, height = self._shape(_AROUND * face.width)
        person.framed = width < (_ENDS if person.framed else _BEGINS) * self.whole.width
        if not person.framed:
            return None
        return _around(face.left + face.width / 2, face.top + (0.5 + _BELOW) * face.height, width, height)

    def _choose(self, now: int) -> View:
        owner, people = self._owner, self._in_turn()
        if owner is not None and owner.settled:
            window = self._window(owner)
        elif people:
            windows = [self._window(p) for p in people]
            if now - self._turn_at > _TURN_MS:
                self._turn, self._turn_at = self._turn + 1, now
            window = None if None in windows else windows[self._turn % len(windows)]
        elif self._kept is not None and now < self._kept[1]:
            return self._kept[0]
        else:
            return self.whole
        if window is None:
            self._kept = None
            return self.whole
        if self._kept is not None and not window.differs(self._kept[0]):
            window = self._kept[0]
        self._kept = window, now + _KEEPS_MS
        return window

    def _in_turn(self) -> list[_Person]:
        people = sorted((p for p in self._people if p.settled), key=lambda p: -p.face.width)
        return [p for p in people if p.face.width >= _NEAR_ENOUGH * people[0].face.width][:_MOST]

    def _together(self, views: Sequence[View]) -> View:
        """The smallest one that holds them all."""
        left, top = min(v.left for v in views), min(v.top for v in views)
        right, bottom = max(v.left + v.width for v in views), max(v.top + v.height for v in views)
        width, height = self._shape(max(right - left, (bottom - top) * self.whole.width / self.whole.height))
        if width >= _BEGINS * self.whole.width:
            return self.whole
        return _around((left + right) / 2, (top + bottom) / 2, width, height)

    def _find_people(self, now: int, frame: ImageArray, *, moving: bool) -> None:
        every = _MOVING_MS if moving else _STILL_MS
        if any(not p.settled for p in self._people):
            every = _FIRST_MS
        if self._looked_at is not None and now - self._looked_at < every:
            return
        self._looked_at = now
        faces: tuple[Face, ...] = ()
        if not self._people or any(self._near(p.face) for p in self._people):
            faces = self._finder.find(frame, closely=False)
        if not any(self._near(f) for f in faces):
            faces = self._finder.find(frame, closely=True)
        left = list(self._people)
        for face in faces:
            if _AROUND * face.width < _TOO_FAR * self.whole.width:
                continue
            x = face.left + face.width / 2
            same = min(left, key=lambda p: abs(p.at[0] - x), default=None)
            if same is None or abs(same.at[0] - x) > max(face.width, same.face.width):
                self._people.append(same := _Person())
            else:
                left.remove(same)
            same.see(face)
        for person in left:
            person.missed += 1
            if person.missed >= (_MISSED if person.settled else _MISTAKEN):
                self._people.remove(person)
                if person is self._owner:
                    self._owner = None

    def _near(self, face: Face) -> bool:
        return _AROUND * face.width >= _ENDS * self.whole.width

    def _lose_hand(self, now: int) -> None:
        """It has gone. Meanwhile, nobody has looked where the people are."""
        if self._held is not None and self._held != self.whole:
            self._kept = self._inside(self._held), now + (_KEEPS_MS if self._people else _FORGETS_MS)
        self._rest(self.whole)
        self._held, self._looked_at, self._turn_at = None, None, now
        for person in self._people:
            person.looks = person.looks[-1:]

    def _place(self, hand: Hand, view: View) -> tuple[float, float, float]:
        """Where the hand is in the camera's picture, and its palm's length as a share of the whole view's height."""
        x, y = hand.landmarks[:, :2].mean(axis=0).tolist()
        x = 1 - x if self._mirrored else x
        palm = palm_length(hand.image_points()) * view.height / self.whole.height
        return view.left + x * view.width, view.top + y * view.height, palm

    def _nearest(self, x: float, y: float) -> _Person | None:
        """Whose hand this is."""
        tall = self._size[1] / self._size[0]

        def away(person: _Person) -> float:
            return math.hypot(person.at[0] - x, (person.at[1] - y) * tall) / person.face.width

        person = min((p for p in self._people if p.settled), key=away, default=None)
        return person if person is not None and away(person) <= _REACH else None

    def _best(self, x: float, y: float, palm: float, wanted: Handedness) -> View:
        """The view for this hand."""
        if palm >= _LARGE_HAND:
            return self.whole
        if self._owner is not None:
            return self._window(self._owner) or self.whole
        width, height = self._shape(palm / _PALM * self.whole.width)
        if width >= _BEGINS * self.whole.width:
            return self.whole
        side = _HAND_AT[0] if wanted is Handedness.RIGHT else 1 - _HAND_AT[0]
        return _around(x + (0.5 - side) * width, y + (0.5 - _HAND_AT[1]) * height, width, height)

    def _next_part(self) -> View:
        """A quarter of the picture, and another one the next time: first along the middle, then above and below."""
        part = next(self._parts, None)
        if part is None:
            whole, (width, height) = self.whole, self._shape(self.whole.width / 2)
            places = itertools.product((0.5, 0.25, 0.75), repeat=2)
            self._parts = iter(
                [_around(whole.left + x * whole.width, whole.top + y * whole.height, width, height) for y, x in places]
            )
            part = next(self._parts)
        return part
