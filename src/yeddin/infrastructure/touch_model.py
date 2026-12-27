"""Do the tips of the thumb and the index touch? Seen in the camera picture, by a small trained network.

The hand's points can't tell: with the fingers a few millimetres apart they are as near to each other as when they
touch, from the side and even more from the front, where the index hides its own tip (docs/DIFFICULTIES.md,
2026-12-26). The picture shows the gap. So the network gets both: a small picture of the two fingertips, cut out so
that every hand stands upright and has the same size, and the hand's points in the frame of that picture.

It is trained by ``tools/train_touch.py`` on pictures of a jointed 3-D hand, for which it is known exactly whether the
fingers touch. The file holds the networks as ``gesture_model`` describes it, each with two branches (the picture, the
points) that a common end joins; their answers are averaged.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

from yeddin.domain.hand import NUM_LANDMARKS, FloatArray, Landmark
from yeddin.domain.ports import ImageArray
from yeddin.infrastructure.gesture_model import CHECK_TOLERANCE, Layer, ModelError, build_layer

FORMAT = 3
Pixels = npt.NDArray[np.floating[Any]]  # places in the picture
_CUT, _CUT_WIDTH = 96, 1.2  # the first cut-out: pixels, palm lengths
_SIZE, _WIDTH = 56, 0.75  # and what the network sees of it
_FAR = 4.0  # palm lengths: a point farther away than this is a mistake of the tracker
_THUMB, _INDEX, _MIDDLE = Landmark.THUMB_TIP, Landmark.INDEX_TIP, Landmark.MIDDLE_TIP
POINTS_SIZE = NUM_LANDMARKS * 3 + 8


def _palm(points: Pixels, flipped: bool) -> tuple[Pixels, Pixels, Pixels, float]:
    """The middle between the fingertips, the hand's right and up, and its palm length, in pixels."""
    palm = points[Landmark.MIDDLE_MCP] - points[Landmark.WRIST]
    length = max(float(np.linalg.norm(palm)), 1e-6)
    up = palm / length
    right = np.array((-up[1], up[0])) * (-1.0 if flipped else 1.0)
    return (points[_THUMB] + points[_INDEX]) / 2, right, up, length


def _window(centre: Pixels, right: Pixels, up: Pixels, scale: float, size: int) -> Pixels:
    turn = np.stack((right * scale, -up * scale), axis=1)
    return np.concatenate((turn, (centre - turn @ np.full(2, (size - 1) / 2))[:, None]), axis=1)


def cut_out(rgb: ImageArray, points: Pixels, *, flipped: bool) -> ImageArray:
    """The fingertips, ``_CUT`` pixels wide and high. ``points``: (21, 2) pixels. ``flipped``: it looks like a left
    hand does in a mirror."""
    centre, right, up, palm = _palm(points, flipped)
    half = int(_CUT_WIDTH * palm * 0.75) + 8  # the diagonal of the window
    low = np.clip(centre.astype(int) - half, 0, None)
    part = rgb[low[1] : max(int(centre[1]) + half, 1), low[0] : max(int(centre[0]) + half, 1)]
    if min(part.shape[:2]) < 2:  # the fingertips are outside the picture
        return np.zeros((_CUT, _CUT, 3), np.uint8)
    scale = _CUT_WIDTH * palm / _CUT
    if scale > 1.5:  # several pixels become one
        part = np.asarray(cv2.GaussianBlur(part, (0, 0), scale / 2.5), np.uint8)
    window = _window(centre - low, right, up, scale, _CUT)
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    cut = cv2.warpAffine(part, window, (_CUT, _CUT), flags=flags, borderMode=cv2.BORDER_REPLICATE)
    return np.asarray(cut, np.uint8)


def as_input(cut: ImageArray) -> FloatArray:
    """The middle of a cut-out, its brightness and contrast evened out."""
    scale = _WIDTH * _CUT / _CUT_WIDTH / _SIZE
    window = _window(np.full(2, (_CUT - 1) / 2), np.array((1.0, 0.0)), np.array((0.0, -1.0)), scale, _SIZE)
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    x = cv2.warpAffine(cut, window, (_SIZE, _SIZE), flags=flags, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    return np.asarray((x - x.mean()) / (x.std() + 12), np.float32)


def points_input(points: Pixels, depth: Pixels, *, flipped: bool) -> FloatArray:
    """The hand's points in the frame of the cut-out, in palm lengths, and how far apart the fingertips are."""
    centre, right, up, palm = _palm(points, flipped)
    away = points - centre
    z = depth - (depth[_THUMB] + depth[_INDEX]) / 2
    p = np.clip(np.stack((away @ right, -(away @ up), z), axis=1) / palm, -_FAR, _FAR)
    index, middle = p[_THUMB] - p[_INDEX], p[_THUMB] - p[_MIDDLE]
    gaps = 2 * np.linalg.norm(index[:2]), 2 * np.linalg.norm(index)
    return np.concatenate((p.ravel(), index, middle, gaps)).astype(np.float32)


@dataclass(frozen=True, slots=True)
class _Network:
    picture: tuple[Layer, ...]
    points: tuple[Layer, ...]
    end: tuple[Layer, ...]

    def __call__(self, picture: FloatArray, points: FloatArray) -> FloatArray:
        for layer in self.picture:
            picture = layer(picture)
        for layer in self.points:
            points = layer(points)
        x = np.concatenate((picture, points), axis=1)
        for layer in self.end:
            x = layer(x)
        return x[:, 0]


class TouchModel:
    """Implements the ``TouchReader`` port."""

    def __init__(self, networks: Sequence[_Network], meta: Mapping[str, Any]) -> None:
        self._networks, self.meta = tuple(networks), meta

    @classmethod
    def load(cls, path: Path) -> TouchModel:
        try:
            with np.load(path) as z:
                arrays = {k: z[k] for k in z.files}
            spec = json.loads(str(arrays.pop("spec")))
            if spec.get("format") != FORMAT:
                raise ModelError(f"model format {spec.get('format')!r}, this Yeddin reads {FORMAT}")
            networks = []
            for m in range(int(spec["members"])):
                parts = [
                    tuple(
                        build_layer(
                            layer,
                            [arrays[f"m{m}_{part}{i}_{j}"].astype(np.float32) for j in range(layer["weights"])],
                        )
                        for i, layer in enumerate(spec[part])
                    )
                    for part in ("picture", "points", "end")
                ]
                networks.append(_Network(*parts))
            model = cls(networks, spec)
            got = model.predict(arrays["check_picture"], arrays["check_points"])
        except ModelError:
            raise
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            raise ModelError(f"{path.name}: unreadable model file ({exc})") from exc
        diff = float(np.abs(got - arrays["check_y"]).max())
        if not diff <= CHECK_TOLERANCE:
            raise ModelError(f"{path.name}: outputs differ from Keras by {diff:.2g} (> {CHECK_TOLERANCE})")
        return model

    def predict(self, pictures: FloatArray, points: FloatArray) -> FloatArray:
        """(N, 56, 56, 3) and (N, 71) -> N probabilities."""
        answers = [network(pictures.astype(np.float32), points.astype(np.float32)) for network in self._networks]
        return np.asarray(np.mean(answers, axis=0), np.float32)

    def read(self, rgb: ImageArray, landmarks: FloatArray, *, flipped: bool) -> float:
        height, width = rgb.shape[:2]
        points = np.asarray(landmarks[:, :2] * (width, height), np.float64)
        depth = np.asarray(landmarks[:, 2] * width, np.float64)
        picture = as_input(cut_out(rgb, points, flipped=flipped))
        return float(self.predict(picture[None], points_input(points, depth, flipped=flipped)[None])[0])
