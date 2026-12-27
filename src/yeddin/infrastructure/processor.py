"""What this computer's processor offers to the speech models."""

from __future__ import annotations

import importlib
import os
import platform


def threads(cores: int | None = None) -> int:
    """Half of them, since a system usually counts every core twice, but three of four: one is enough for the hand
    (docs/DIFFICULTIES.md, 2026-12-27)."""
    cores = cores or os.cpu_count() or 2
    return max(1, min(6, max(cores // 2, min(3, cores - 1))))


def lacks(needed: tuple[str, ...]) -> list[str]:
    """NumPy knows what this one can. Other makes, like Apple's, need none of it, and NumPy says that they lack it."""
    if platform.machine().lower() not in ("x86_64", "amd64"):
        return []
    has: dict[str, bool] = importlib.import_module("numpy._core._multiarray_umath").__cpu_features__
    return [name for name in needed if not has[name]]
