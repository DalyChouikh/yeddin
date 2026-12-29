"""An idea to be judged, not a part of Yeddin: while no hand is found, search a part of the picture, not the whole.

The search looks at a small copy of the picture. In a part of it, a hand is bigger. On photos of strangers' open hands
that Yeddin missed, this found about half of them. It needs the picture, so a recording can only judge it if it ran
along. What it finds goes into the file beside what Yeddin finds, and changes nothing for Yeddin.
"""

from __future__ import annotations

from pathlib import Path

import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from yeddin.core.settings import TrackingSettings
from yeddin.domain.hand import Hand
from yeddin.domain.ports import ImageArray
from yeddin.infrastructure.mediapipe_tracker import resolve_handedness
from yeddin.infrastructure.quiet_mediapipe import use_quiet_copy

#: Left, top and size, as shares of the picture: the upper middle, the left and the right.
PARTS = ((0.125, 0.0, 0.75), (0.0, 0.1, 0.67), (0.33, 0.1, 0.67))


class SecondLook:
    def __init__(self, model: Path, settings: TrackingSettings, *, mirrored: bool) -> None:
        use_quiet_copy()
        self._mirrored = mirrored
        self._part, self._follows, self._last = 0, False, -1
        self._landmarker = vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(model)),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=settings.min_detection_confidence,
                min_hand_presence_confidence=settings.min_presence_confidence,
                min_tracking_confidence=settings.min_tracking_confidence,
            )
        )

    def update(self, rgb: ImageArray, now: int, *, found: bool, searched: bool) -> Hand | None:
        """``found``: Yeddin has a hand in this picture. ``searched``: it has looked for one. The second look takes the
        pictures that Yeddin leaves out while it waits, so that it costs Yeddin no time."""
        if found:
            self._follows = False
            return None
        if searched and not self._follows:
            return None
        return self._look(rgb, now)

    def _look(self, rgb: ImageArray, now: int) -> Hand | None:
        height, width = rgb.shape[:2]
        x, y, size = PARTS[self._part]
        left, right = int(x * width), int((x + size) * width)
        top, bottom = int(y * height), int((y + size) * height)
        self._last = max(now, self._last + 1)
        part = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb[top:bottom, left:right]))
        result = self._landmarker.detect_for_video(part, self._last)
        self._follows = bool(result.hand_landmarks)
        if not self._follows:
            self._part = (self._part + 1) % len(PARTS)
            return None
        points = np.array([(p.x, p.y, p.z) for p in result.hand_landmarks[0]], np.float32)
        points[:, 0] = (left + points[:, 0] * (right - left)) / width
        points[:, 1] = (top + points[:, 1] * (bottom - top)) / height
        points[:, 2] *= (right - left) / width
        best = result.handedness[0][0]
        return Hand(
            landmarks=points,
            world=np.array([(p.x, p.y, p.z) for p in result.hand_world_landmarks[0]], np.float32),
            handedness=resolve_handedness(best.category_name, mirrored=self._mirrored),
            score=float(best.score),
            aspect=width / height,
        )

    def close(self) -> None:
        self._landmarker.close()
