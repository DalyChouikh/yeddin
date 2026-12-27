"""Turns wheel units into whole notches, for programs that know nothing finer."""

from __future__ import annotations

NOTCH = 120  # wheel units


class Wheel:
    """Keeps what isn't a whole notch yet for the next time."""

    def __init__(self) -> None:
        self._rest = 0

    def notches(self, units: int) -> int:
        if units * self._rest < 0:
            self._rest = 0  # the other way: what was left of this way doesn't count against it
        self._rest += units
        whole = int(self._rest / NOTCH)
        self._rest -= whole * NOTCH
        return whole
