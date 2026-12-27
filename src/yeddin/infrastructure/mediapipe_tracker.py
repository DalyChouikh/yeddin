"""MediaPipe Hand Landmarker adapter implementing the ``HandTracker`` port."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from yeddin.core.settings import TrackingSettings
from yeddin.domain.geometry import palm_length
from yeddin.domain.hand import Hand, Handedness, Landmark
from yeddin.domain.ports import ImageArray, TouchReader
from yeddin.infrastructure.quiet_mediapipe import use_quiet_copy

log = logging.getLogger(__name__)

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

    With ``touch``, each hand also says whether its thumb and index touch: only the picture shows it.
    """

    def __init__(
        self, model_path: Path, settings: TrackingSettings, *, mirrored: bool = True, touch: TouchReader | None = None
    ) -> None:
        use_quiet_copy()
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=settings.max_hands,
            min_hand_detection_confidence=settings.min_detection_confidence,
            min_hand_presence_confidence=settings.min_presence_confidence,
            min_tracking_confidence=settings.min_tracking_confidence,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._mirrored, self._touch = mirrored, touch
        self._last_timestamp = -1
        log.info("Hand landmarker ready (max %d hand(s))", settings.max_hands)

    def detect(self, rgb: ImageArray, timestamp_ms: int) -> tuple[Hand, ...]:
        # MediaPipe rejects non-increasing timestamps; guard against clock ties.
        timestamp_ms = max(timestamp_ms, self._last_timestamp + 1)
        self._last_timestamp = timestamp_ms
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        aspect = rgb.shape[1] / rgb.shape[0]
        hands = tuple(
            self._to_hand(points, world, categories, aspect)
            for points, world, categories in zip(
                result.hand_landmarks, result.hand_world_landmarks, result.handedness, strict=True
            )
        )
        if self._touch is None:
            return hands
        return tuple(look_at(hand, rgb, self._touch, mirrored=self._mirrored) for hand in hands)

    def close(self) -> None:
        self._landmarker.close()

    def _to_hand(self, points: Sequence[Any], world: Sequence[Any], categories: Sequence[Any], aspect: float) -> Hand:
        best = categories[0]
        return Hand(
            landmarks=_as_array(points),
            world=_as_array(world),
            handedness=resolve_handedness(best.category_name, mirrored=self._mirrored),
            score=float(best.score),
            aspect=aspect,
        )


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
