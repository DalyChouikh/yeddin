"""Which part of the camera's picture drives the whole screen.

It begins where the settings say, which is a hand held up at a desk. Strangers hold theirs lower: with the elbow on an
armrest, or lying in bed, it never gets there. So a hand that stays beyond an edge takes the part along, as a finger
pushes a sheet of paper. Inside it, nothing moves.

- **It has to stay there** (``STAYS_S``): one picture in which the tracker misplaces the hand moves nothing.
- **The part stays inside the picture,** or an edge of the screen would need a hand that the camera doesn't see.
- **Only the edges push it.** Letting it go on from where a hand is put down, as a mouse that is lifted, was tried: it
  wanders off with every scroll and fist, and the hand ends up high in the picture (docs/DIFFICULTIES.md, 2026-12-27).
"""

from __future__ import annotations

from collections import deque

Point = tuple[float, float]
Region = tuple[float, float, float, float]  # left, top, right, bottom, 0..1 of the user's view

STAYS_S = 0.15
#: As near to the edges of the picture as the part may come: a hand needs some room beyond it, and has to be seen whole.
_VIEW: Region = (0.08, 0.08, 0.92, 0.93)


class Reach:
    """Positions are in screen heights: x from 0 to ``aspect``, y from 0 to 1."""

    def __init__(self, region: Region, aspect: float) -> None:
        self._region = region
        self._size: Point = (aspect, 1.0)
        self._shift = [0.0, 0.0]  # how far the part has been taken along
        left, top, right, bottom = region
        self._unit: Point = ((right - left) / aspect, bottom - top)
        # the settings' own place is always allowed
        self._lowest = [min(0.0, (_VIEW[k] - region[k]) / self._unit[k]) for k in (0, 1)]
        self._highest = [max(0.0, (_VIEW[k + 2] - region[k + 2]) / self._unit[k]) for k in (0, 1)]
        self._seen: deque[tuple[float, Point]] = deque()

    @property
    def moved(self) -> Point:
        """How far the part has been taken along, as a share of the picture's width and height."""
        return self._shift[0] * self._unit[0], self._shift[1] * self._unit[1]

    def measure(self, x: float, y: float) -> Point:
        """A place in the picture, measured from the part's first place. It grows evenly, also beyond the edges."""
        return (x - self._region[0]) / self._unit[0], (y - self._region[1]) / self._unit[1]

    def follow(self, now: float, hand: Point) -> Point:
        """The place on the screen that belongs to ``hand`` (as ``measure`` gives it), once it has pushed."""
        self._seen.append((now, hand))
        while len(self._seen) > 1 and now - self._seen[1][0] >= STAYS_S:
            self._seen.popleft()
        if now - self._seen[0][0] >= STAYS_S:
            self._shift = [self._pushed(axis) for axis in (0, 1)]
        x, y = (min(max(hand[k] - self._shift[k], 0.0), self._size[k]) for k in (0, 1))
        return x, y

    def let_go(self) -> None:
        """The hand does something else for now."""
        self._seen.clear()

    def _pushed(self, axis: int) -> float:
        """As far as every recent place of the hand asks for; nowhere if one of them was inside."""
        now = self._shift[axis]
        wanted = [min(max(now, hand[axis] - self._size[axis]), hand[axis]) for _, hand in self._seen]
        to = max(now, min(wanted)) if min(wanted) > now else min(now, max(wanted))
        return min(max(to, self._lowest[axis]), self._highest[axis])
