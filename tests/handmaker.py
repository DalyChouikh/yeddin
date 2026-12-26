"""Builds synthetic but anatomically plausible hands for tests (world coordinates in metres, y = up the hand)."""

from __future__ import annotations

import numpy as np

from yeddin.domain.hand import NUM_LANDMARKS, Hand, Handedness, Landmark

L = Landmark
_MCP_X = {"index": -0.025, "middle": 0.0, "ring": 0.022, "pinky": 0.042}
_CHAINS = {
    "index": (L.INDEX_MCP, L.INDEX_PIP, L.INDEX_DIP, L.INDEX_TIP),
    "middle": (L.MIDDLE_MCP, L.MIDDLE_PIP, L.MIDDLE_DIP, L.MIDDLE_TIP),
    "ring": (L.RING_MCP, L.RING_PIP, L.RING_DIP, L.RING_TIP),
    "pinky": (L.PINKY_MCP, L.PINKY_PIP, L.PINKY_DIP, L.PINKY_TIP),
}


def make_hand(
    *,
    extended: frozenset[str] = frozenset({"thumb", "index", "middle", "ring", "pinky"}),
    pinch: str | None = None,
    handedness: Handedness = Handedness.RIGHT,
    image_xy: tuple[float, float] = (0.5, 0.5),
    scale: float = 1.0,
    pinch_gap: float = 0.004,
) -> Hand:
    """``pinch``: 'index' or 'middle' puts the thumb tip ``pinch_gap`` metres beside that fingertip.
    ``image_xy``: where INDEX_MCP appears. Image coordinates use the world offsets (aspect 1, depth 0)."""
    w = np.zeros((NUM_LANDMARKS, 3), np.float32)
    for name, (mcp, pip, dip, tip) in _CHAINS.items():
        x = _MCP_X[name]
        w[mcp] = (x, 0.09, 0)
        if name in extended:
            w[pip], w[dip], w[tip] = (x, 0.13, 0), (x, 0.155, 0), (x, 0.175, 0)
        else:  # curled towards the palm
            w[pip], w[dip], w[tip] = (x, 0.115, -0.02), (x, 0.10, -0.035), (x, 0.08, -0.03)
    w[L.THUMB_CMC], w[L.THUMB_MCP] = (-0.03, 0.02, 0), (-0.05, 0.04, 0)
    if "thumb" in extended:
        w[L.THUMB_IP], w[L.THUMB_TIP] = (-0.07, 0.06, 0), (-0.10, 0.075, 0)
    else:
        w[L.THUMB_IP], w[L.THUMB_TIP] = (-0.04, 0.06, -0.02), (-0.03, 0.045, -0.02)
    if pinch is not None:
        tip = {"index": L.INDEX_TIP, "middle": L.MIDDLE_TIP}[pinch]
        w[L.THUMB_TIP] = w[tip] + (-pinch_gap, -0.003, 0.0)  # on the side away from the next finger
    w *= scale

    image = np.zeros((NUM_LANDMARKS, 3), np.float32)
    image[:, 0] = image_xy[0] + (w[:, 0] - w[L.INDEX_MCP, 0])
    image[:, 1] = image_xy[1] - (w[:, 1] - w[L.INDEX_MCP, 1])
    return Hand(landmarks=image, world=w, handedness=handedness, score=0.98)


OPEN = frozenset({"thumb", "index", "middle", "ring", "pinky"})
FIST: frozenset[str] = frozenset()


def front_pinch(*, gap: float = 0.0, drop: float = 0.0) -> Hand:
    """An index pinch in a hand that faces the camera: the index folds down over the thumb, its tip below the thumb's.
    ``gap``: metres between the thumb and the index; ``drop``: how much lower the index hangs."""
    hand = make_hand(extended=frozenset({"index"}))
    w = hand.world.copy()
    x = float(w[L.INDEX_MCP, 0]) - 0.015  # it leans away from the other fingers
    w[L.INDEX_PIP], w[L.INDEX_DIP], w[L.INDEX_TIP] = (x, 0.12, 0), (x, 0.115 - drop, 0), (x, 0.085 - drop, 0)
    w[L.THUMB_IP], w[L.THUMB_TIP] = (x - 0.03, 0.08, 0), (x - gap, 0.108 - drop, 0)
    image = hand.landmarks.copy()
    image[:, 0], image[:, 1] = 0.5 + (w[:, 0] - w[L.INDEX_MCP, 0]), 0.5 - (w[:, 1] - w[L.INDEX_MCP, 1])
    return Hand(landmarks=image, world=w, handedness=hand.handedness, score=hand.score)


POINT = frozenset({"index"})
