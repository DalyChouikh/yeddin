"""MediaPipe Hand Landmarker adapter implementing the ``HandTracker`` port."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from yeddin.core.settings import TrackingSettings
from yeddin.domain.geometry import palm_length
from yeddin.domain.hand import Hand, Handedness, Landmark
from yeddin.domain.ports import ImageArray, TouchReader
from yeddin.infrastructure.quiet_mediapipe import use_quiet_copy

log = logging.getLogger(__name__)

#: Looking for a second hand doubles the work (17 ms a picture instead of 8), so it waits until the only one found has
#: been the wrong one for this long. A lone hand is often taken for the other one, but in 63 of 64 cases for less than
#: this (52 clips of IPN Hand, measured 2026-12-27).
_WRONG_HAND_MS = 400
#: How long the picture has to be empty before one hand is enough again. Until then, two cost nothing extra.
_EMPTY_MS = 2000
#: While the mouse hand is there, the other one is looked for in every so many pictures (0.33 s), and once it is found
#: in every one. A look costs as much as the mouse hand does, 9 ms.
_LOOK_EVERY = 10
#: Around the mouse hand, this much is painted over for that, in palm lengths; a hand nearer than this to its middle is
#: what is left of it.
_COVER, _SAME = 0.25, 0.7
_GREY = (110, 110, 110)
#: Fingertips this far apart in the picture, in palm lengths, don't touch, so nobody needs to look.
_FAR_APART = 0.8
_SWAP = {Handedness.LEFT: Handedness.RIGHT, Handedness.RIGHT: Handedness.LEFT}


class MediaPipeHandTracker:
    """Runs the landmarker in VIDEO mode: after the first detection it *tracks* the hand from frame to frame
    and only re-runs the palm detector when tracking is lost, which is several times faster than per-image
    detection.

    Handedness: tested on 2026-12-05 with a real webcam. On mirrored (selfie) frames, MediaPipe's raw label was
    the opposite of the user's real hand (right hand -> "Left"). The label is therefore swapped when ``mirrored``
    is true, so "Left"/"Right" always name the user's real hands (see docs/DIFFICULTIES.md).

    It looks for one hand, and sticks to it: while the user's other hand is in the picture, the one that moves the mouse
    would never be found. Then a second landmarker looks for two, until the picture stays empty. It isn't given up
    earlier, because the first one would find the hand anew, at a slightly different place.

    With ``both``, the other hand is found by a landmarker of its own, in a picture where the mouse hand is painted
    over. So the mouse hand is found exactly as if it were alone: the cursor doesn't jump when the other one appears.

    With ``touch``, each hand also says whether its thumb and index touch: only the picture shows it.
    """

    def __init__(
        self, model_path: Path, settings: TrackingSettings, *, mirrored: bool = True, touch: TouchReader | None = None
    ) -> None:
        use_quiet_copy()
        self._model_path, self._settings = model_path, settings
        self._mirrored, self._touch = mirrored, touch
        self._last_timestamp = -1
        self._one = self._landmarker(hands=1)
        self._two: Any = None
        self._wrong_since: int | None = None
        self._seen_at = 0  # by the second landmarker
        self._beside: Any = None  # the one for the other hand
        self._beside_there, self._unlooked = False, 0
        log.info("Hand landmarker ready")

    def _landmarker(self, hands: int) -> Any:
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(self._model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=hands,
            min_hand_detection_confidence=self._settings.min_detection_confidence,
            min_hand_presence_confidence=self._settings.min_presence_confidence,
            min_tracking_confidence=self._settings.min_tracking_confidence,
        )
        return vision.HandLandmarker.create_from_options(options)

    def detect(self, rgb: ImageArray, timestamp_ms: int, wanted: Handedness, *, both: bool = False) -> tuple[Hand, ...]:
        # MediaPipe rejects non-increasing timestamps; guard against clock ties.
        timestamp_ms = max(timestamp_ms, self._last_timestamp + 1)
        self._last_timestamp = timestamp_ms
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        hands = self._find(image, timestamp_ms, wanted)
        if both and self._two is None and len(hands) == 1 and hands[0].handedness is wanted:
            hands += self._look_beside(image.numpy_view(), timestamp_ms, hands[0])
        else:
            self._beside_there = False
        if self._touch is None:
            return hands
        return tuple(look_at(hand, rgb, self._touch, mirrored=self._mirrored) for hand in hands)

    def _find(self, image: Any, now: int, wanted: Handedness) -> tuple[Hand, ...]:
        if self._two is None:
            hands = self._run(self._one, image, now)
            if not hands or hands[0].handedness is wanted:
                self._wrong_since = None
            elif self._wrong_since is None:
                self._wrong_since = now
            if self._wrong_since is None or now - self._wrong_since < _WRONG_HAND_MS:
                return hands
            self._two, self._seen_at = self._landmarker(hands=2), now
        hands = self._run(self._two, image, now)
        if hands:
            self._seen_at = now
        elif now - self._seen_at > _EMPTY_MS:
            self._forget_two()
        return hands

    def _look_beside(self, rgb: ImageArray, now: int, hand: Hand) -> tuple[Hand, ...]:
        """The other hand, if it is there."""
        self._unlooked += 1
        if not self._beside_there and self._unlooked < _LOOK_EVERY:
            return ()
        self._unlooked = 0
        if self._beside is None:
            self._beside = self._landmarker(hands=1)
        rest = mp.Image(image_format=mp.ImageFormat.SRGB, data=without(hand, rgb))
        here, palm = hand.image_points()[:, :2].mean(axis=0), palm_length(hand.image_points())
        others = [
            replace(other, handedness=_SWAP[hand.handedness])  # whatever it looks like: the first one is the mouse hand
            for other in self._run(self._beside, rest, now)
            if float(np.linalg.norm(other.image_points()[:, :2].mean(axis=0) - here)) > _SAME * palm
        ]
        self._beside_there = bool(others)
        return tuple(others)

    def _forget_two(self) -> None:
        if self._two is not None:
            self._two.close()
        self._two = self._wrong_since = None

    def _run(self, landmarker: Any, image: Any, now: int) -> tuple[Hand, ...]:
        result = landmarker.detect_for_video(image, now)
        aspect = image.width / image.height
        return tuple(
            self._to_hand(points, world, categories, aspect)
            for points, world, categories in zip(
                result.hand_landmarks, result.hand_world_landmarks, result.handedness, strict=True
            )
        )

    def close(self) -> None:
        self._forget_two()
        if self._beside is not None:
            self._beside.close()
        self._one.close()

    def _to_hand(self, points: Sequence[Any], world: Sequence[Any], categories: Sequence[Any], aspect: float) -> Hand:
        best = categories[0]
        return Hand(
            landmarks=_as_array(points),
            world=_as_array(world),
            handedness=resolve_handedness(best.category_name, mirrored=self._mirrored),
            score=float(best.score),
            aspect=aspect,
        )


def without(hand: Hand, rgb: ImageArray) -> ImageArray:
    """The picture with the hand painted over."""
    height, width = rgb.shape[:2]
    outline = cv2.convexHull(hand.landmarks[:, :2] * np.array((width, height), np.float32)).astype(np.int32)
    around = max(round(2 * _COVER * palm_length(hand.image_points()) * height), 1)
    covered = rgb.copy()
    cv2.fillConvexPoly(covered, outline, _GREY)
    cv2.polylines(covered, [outline], isClosed=True, color=_GREY, thickness=around)
    return covered


def look_at(hand: Hand, rgb: ImageArray, touch: TouchReader, *, mirrored: bool) -> Hand:
    """The hand, knowing whether its thumb and index are seen to touch."""
    points = hand.image_points()
    gap = float(np.linalg.norm(points[Landmark.THUMB_TIP, :2] - points[Landmark.INDEX_TIP, :2]))
    if gap > _FAR_APART * palm_length(points):
        return replace(hand, touch=0.0)
    flipped = (hand.handedness is Handedness.LEFT) == mirrored
    return replace(hand, touch=touch.read(rgb, hand.landmarks, flipped=flipped))


def resolve_handedness(raw_label: str, *, mirrored: bool) -> Handedness:
    """Map MediaPipe's label to the user's real hand (raw label is inverted on mirrored frames, measured)."""
    handedness = Handedness(raw_label)
    return _SWAP[handedness] if mirrored else handedness


def _as_array(points: Sequence[Any]) -> np.ndarray:
    return np.array([(p.x, p.y, p.z) for p in points], dtype=np.float32)
