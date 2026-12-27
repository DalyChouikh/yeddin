"""What a webcam does to a picture."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

Array = npt.NDArray[Any]


def smear(length: int, degrees: float) -> Array:
    """The kernel of something that moves ``length`` pixels while the picture is taken."""
    line = np.zeros((length, length), np.float32)
    line[length // 2] = 1
    middle = ((length - 1) / 2,) * 2
    line = cv2.warpAffine(line, cv2.getRotationMatrix2D(middle, degrees, 1), (length, length))
    return np.asarray(line / max(line.sum(), 1e-3))
