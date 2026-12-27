"""Hand model shared by every layer. Pure Python + NumPy: no camera, no ML framework, no UI."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from enum import IntEnum, StrEnum

import numpy as np
import numpy.typing as npt

NUM_LANDMARKS = 21

FloatArray = npt.NDArray[np.float32]


class Landmark(IntEnum):
    """The 21 hand keypoints, in MediaPipe order."""

    WRIST = 0
    THUMB_CMC = 1
    THUMB_MCP = 2
    THUMB_IP = 3
    THUMB_TIP = 4
    INDEX_MCP = 5
    INDEX_PIP = 6
    INDEX_DIP = 7
    INDEX_TIP = 8
    MIDDLE_MCP = 9
    MIDDLE_PIP = 10
    MIDDLE_DIP = 11
    MIDDLE_TIP = 12
    RING_MCP = 13
    RING_PIP = 14
    RING_DIP = 15
    RING_TIP = 16
    PINKY_MCP = 17
    PINKY_PIP = 18
    PINKY_DIP = 19
    PINKY_TIP = 20


def _chain(*points: Landmark) -> tuple[tuple[int, int], ...]:
    return tuple((int(a), int(b)) for a, b in itertools.pairwise(points))


L = Landmark
#: Bones drawn between landmarks: the five fingers plus the palm outline.
HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    _chain(L.WRIST, L.THUMB_CMC, L.THUMB_MCP, L.THUMB_IP, L.THUMB_TIP)
    + _chain(L.WRIST, L.INDEX_MCP, L.INDEX_PIP, L.INDEX_DIP, L.INDEX_TIP)
    + _chain(L.MIDDLE_MCP, L.MIDDLE_PIP, L.MIDDLE_DIP, L.MIDDLE_TIP)
    + _chain(L.RING_MCP, L.RING_PIP, L.RING_DIP, L.RING_TIP)
    + _chain(L.WRIST, L.PINKY_MCP, L.PINKY_PIP, L.PINKY_DIP, L.PINKY_TIP)
    + _chain(L.INDEX_MCP, L.MIDDLE_MCP, L.RING_MCP, L.PINKY_MCP)
)
FINGERTIPS: tuple[int, ...] = (L.THUMB_TIP, L.INDEX_TIP, L.MIDDLE_TIP, L.RING_TIP, L.PINKY_TIP)
del L


class Handedness(StrEnum):
    LEFT = "Left"
    RIGHT = "Right"


@dataclass(frozen=True, slots=True, eq=False)
class Hand:
    """One detected hand.

    ``landmarks``: (21, 3) float32. x and y are normalised to [0, 1] in the (mirrored) image; z is depth
    relative to the wrist, in roughly the same scale as x.
    ``world``: (21, 3) float32 in metres, origin at the hand's centre. Its depth is estimated by the model and can
    be off by several centimetres, so it's only used for coarse shape checks.
    ``aspect``: width / height of the image the landmarks are normalised to.
    ``touch``: how surely the tips of the thumb and the index are seen to touch in the picture, 0 to 1. None when nobody
    looked, as in a recording, which keeps only the landmarks.
    """

    landmarks: FloatArray
    world: FloatArray
    handedness: Handedness
    score: float
    aspect: float = 1.0
    touch: float | None = None

    def __post_init__(self) -> None:
        for name in ("landmarks", "world"):
            if getattr(self, name).shape != (NUM_LANDMARKS, 3):
                raise ValueError(f"{name} must have shape ({NUM_LANDMARKS}, 3)")
        if self.aspect <= 0:
            raise ValueError("aspect must be positive")

    def image_points(self) -> FloatArray:
        """Landmarks in true image proportions (all three axes in units of the image height)."""
        return self.landmarks * np.array((self.aspect, 1.0, self.aspect), np.float32)


@dataclass(frozen=True, slots=True, eq=False)
class TrackingResult:
    """Everything the tracker found in one frame."""

    timestamp_ms: int
    hands: tuple[Hand, ...]
    inference_ms: float
