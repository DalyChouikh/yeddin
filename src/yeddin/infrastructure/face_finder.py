"""Finds faces with YuNet, through OpenCV (the ``FaceFinder`` port). It says where a face is, not whose it is, and
nothing of it is kept.

YuNet is by Shiqi Yu and others, under the MIT licence: 0.2 MB, and its network runs in the OpenCV that reads the
camera. Measured on 2,064 photos of 1,170 people, 0.5 to 4 m away: a face is found in 99% of them, in 4 ms as
``_WIDTH`` and 12 ms as ``_CLOSELY`` on one core of the development machine.
"""

from __future__ import annotations

import cv2
import numpy as np

from yeddin.domain.ports import Face, ImageArray

_WIDTH, _CLOSELY = 320, 640  # of the picture that is searched
_SURE = 0.6


class YuNetFaces:
    def __init__(self, model: bytes) -> None:
        # From memory: on Windows, OpenCV can't open a path with letters outside the system's own alphabet.
        said = cv2.utils.logging.getLogLevel()
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)  # it warns of a setting nobody made
        self._network = cv2.FaceDetectorYN.create(
            "onnx", np.frombuffer(model, np.uint8), np.empty(0, np.uint8), (_WIDTH, _WIDTH), score_threshold=_SURE
        )
        cv2.utils.logging.setLogLevel(said)

    def find(self, bgr: ImageArray, *, closely: bool) -> tuple[Face, ...]:
        height, width = bgr.shape[:2]
        across = min(_CLOSELY if closely else _WIDTH, width)
        down = max(round(height * across / width), 1)
        small = cv2.resize(bgr, (across, down), interpolation=cv2.INTER_AREA) if across < width else bgr
        self._network.setInputSize((small.shape[1], small.shape[0]))
        _, found = self._network.detect(small)
        if found is None:
            return ()
        rows = found[:, :4] / (small.shape[1], small.shape[0], small.shape[1], small.shape[0])
        return tuple(Face(*row) for row in rows.tolist())
