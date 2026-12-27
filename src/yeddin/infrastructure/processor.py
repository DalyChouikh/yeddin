"""What this computer's processor offers to the speech models."""

from __future__ import annotations

import os


def threads(cores: int | None = None) -> int:
    """Half of them, since a system usually counts every core twice, but three of four: one is enough for the hand
    (docs/DIFFICULTIES.md, 2026-12-27)."""
    cores = cores or os.cpu_count() or 2
    return max(1, min(6, max(cores // 2, min(3, cores - 1))))
