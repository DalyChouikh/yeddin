"""Scale-invariant hand measurements.

Every distance is divided by the palm length (wrist -> middle-finger knuckle) measured the same way, so the values
don't change with the hand's distance from the camera or the user's hand size.

- Pinches use the image landmarks. Measured on a real recording: while the thumb touched the index, the image
  distance was 0.12-0.20 palm lengths and 0.8-1.0 once released, but the 3-D world landmarks still said 0.3-0.6,
  overlapping with a relaxed hand. ``touch_*`` leaves the depth out as well: in four real index pinches the flat
  distance was 0.06-0.12 while the depth, a guess of the model, brought it to 0.11, 0.15, 0.23 and 0.46, two of them
  past the click limit (docs/DIFFICULTIES.md, 2026-12-23). ``pinch_*`` keeps the depth, for the tools and the rules.
- In a hand that faces the camera the index folds over the thumb, and the tracker puts its tip *past* the thumb's:
  0.27-0.37 apart while they touch, as far as when they are open. So a folded index is measured from its whole last
  joint, not from its tip (``_index_gap``; docs/DIFFICULTIES.md, 2026-12-26).
- Fingertip reach (tip-to-wrist distance, image landmarks) tells a fist from a pinch: in a fist all four
  fingertips curl into the palm, while in a pinch the index reaches out to meet the thumb.
- Finger extension uses the world landmarks: comparing a fingertip's and a middle joint's distance to the wrist is
  a coarse check that tolerates their depth error.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from yeddin.domain.hand import FloatArray, Hand, Landmark

L = Landmark
_FINGERS = (  # (tip, pip) for index, middle, ring, pinky
    (L.INDEX_TIP, L.INDEX_PIP),
    (L.MIDDLE_TIP, L.MIDDLE_PIP),
    (L.RING_TIP, L.RING_PIP),
    (L.PINKY_TIP, L.PINKY_PIP),
)
_KNUCKLES = [L.INDEX_MCP, L.MIDDLE_MCP, L.RING_MCP, L.PINKY_MCP]
_INDEX_TO_THUMB = [L.INDEX_MCP, L.INDEX_PIP, L.INDEX_DIP, L.INDEX_TIP, L.THUMB_TIP]
#: A finger counts as extended when its tip is this much farther from the wrist than its middle joint.
EXTENDED_RATIO = 1.15
#: The thumb's last segment is short compared with its distance to the pinky knuckle, so it needs a lower ratio.
THUMB_EXTENDED_RATIO = 1.05
_MIN_PALM = 1e-6


@dataclass(frozen=True, slots=True)
class HandFeatures:
    pinch_index: float  # thumb tip <-> index tip, in palm lengths
    pinch_middle: float  # thumb tip <-> middle tip, in palm lengths
    extended: tuple[bool, bool, bool, bool, bool]  # thumb, index, middle, ring, pinky
    reach: tuple[float, float, float, float] = (2.0, 2.0, 2.0, 2.0)  # index..pinky tip to wrist, in palm lengths
    touch_index: float = 1.0  # thumb tip <-> end of the index as seen in the image, without depth, in palm lengths
    touch_middle: float = 1.0  # thumb tip <-> middle tip, also without depth
    folded: bool = False  # the index bends back down, as when it lands on the thumb in a hand that faces the camera
    contact: float | None = None  # how surely the picture shows thumb and index touching, 0 to 1 (``Hand.touch``)
    index_height: float = 1.0  # the index tip above its knuckle, along the palm; in a fist it is far below

    @property
    def extended_count(self) -> int:
        return sum(self.extended)


def _dist(points: FloatArray, a: int, b: int) -> float:
    return float(np.linalg.norm(points[a] - points[b]))


def _flat(points: FloatArray, a: int, b: int) -> float:
    return float(np.linalg.norm(points[a, :2] - points[b, :2]))


def _index_gap(points: FloatArray) -> tuple[float, bool]:
    """From the thumb tip to the end of the index: its tip, or the nearest point of its last joint once it is folded."""
    knuckle, middle, last, tip, thumb = points[_INDEX_TO_THUMB, :2]
    joint = tip - last
    if joint @ (middle - knuckle) >= 0:
        return float(np.linalg.norm(tip - thumb)), False
    along = min(max(float((thumb - last) @ joint) / max(float(joint @ joint), 1e-12), 0.0), 1.0)
    return float(np.linalg.norm(last + along * joint - thumb)), True


def _index_height(points: FloatArray) -> float:
    palm = points[L.INDEX_MCP, :2] - points[L.WRIST, :2]
    return float((points[L.INDEX_TIP, :2] - points[L.INDEX_MCP, :2]) @ palm) / max(float(np.linalg.norm(palm)), 1e-9)


def palm_length(points: FloatArray) -> float:
    return max(_dist(points, L.WRIST, L.MIDDLE_MCP), _MIN_PALM)


def knuckle_centre(hand: Hand) -> tuple[float, float]:
    """The steadiest point of the hand during pinches (image coordinates). It moves the cursor."""
    x, y = hand.landmarks[_KNUCKLES, :2].mean(axis=0)
    return float(x), float(y)


def seen_size(hand: Hand) -> float:
    """How large the hand is in the picture, whatever its shape: image heights per metre of it. So it says how far away
    it is. The palm's length alone also halves when the hand only bends towards the camera."""
    image, metres = hand.image_points()[:, :2], hand.world[:, :2]
    image, metres = image - image.mean(axis=0), metres - metres.mean(axis=0)
    return float((image * metres).sum() / max(float((metres * metres).sum()), 1e-9))


def hand_features(hand: Hand) -> HandFeatures:
    w = hand.world
    image = hand.image_points()
    palm = palm_length(image)
    fingers = tuple(_dist(w, tip, L.WRIST) > EXTENDED_RATIO * _dist(w, pip, L.WRIST) for tip, pip in _FINGERS)
    # Thumb: compare against the pinky knuckle, because the thumb folds across the palm rather than towards the wrist.
    thumb = _dist(w, L.THUMB_TIP, L.PINKY_MCP) > THUMB_EXTENDED_RATIO * _dist(w, L.THUMB_IP, L.PINKY_MCP)
    gap, folded = _index_gap(image)
    return HandFeatures(
        pinch_index=_dist(image, L.THUMB_TIP, L.INDEX_TIP) / palm,
        pinch_middle=_dist(image, L.THUMB_TIP, L.MIDDLE_TIP) / palm,
        extended=(thumb, *fingers),  # type: ignore[arg-type]
        reach=tuple(_dist(image, tip, L.WRIST) / palm for tip, _ in _FINGERS),  # type: ignore[arg-type]
        touch_index=gap / palm,
        touch_middle=_flat(image, L.THUMB_TIP, L.MIDDLE_TIP) / palm,
        folded=folded,
        index_height=_index_height(image) / palm,
        contact=hand.touch,
    )
