"""Outputs that do nothing, for the self-test and for tests."""

from __future__ import annotations

from yeddin.domain.ports import MouseButton, SystemKey


class NullPointer:
    aspect = 16 / 9

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        pass

    def press(self, button: MouseButton) -> None:
        pass

    def release(self, button: MouseButton) -> None:
        pass

    def scroll(self, units: int) -> None:
        pass

    def zoom(self, units: int) -> None:
        pass

    def end_zoom(self) -> None:
        pass

    def close(self) -> None:
        pass


class NullKeys:
    def tap(self, key: SystemKey) -> None:
        pass
