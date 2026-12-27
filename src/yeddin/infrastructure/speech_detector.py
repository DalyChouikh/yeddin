"""Is somebody speaking? Silero's detector (MIT), a small network that also knows what it heard before.

Its file is made by ``tools/convert_speech_detector.py``. It is computed here as whisper.cpp does it: the loudness of
129 pitches at four moments of a piece, four layers that look at neighbouring moments, and a memory (LSTM).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import numpy as np
import numpy.typing as npt

from yeddin.domain.ports import Samples

PIECE = 512  # samples in a piece: 32 ms
_MARGIN, _WAVE, _STEP = 64, 256, 128
_STRIDES = (1, 2, 2, 1)
_STARTS = range(0, PIECE + 2 * _MARGIN - _WAVE + 1, _STEP)


def _squash(x: Samples) -> Samples:
    return np.asarray(1 / (1 + np.exp(-x)), np.float32)


class SileroDetector:
    """Implements the ``SpeechDetector`` port."""

    piece = PIECE

    def __init__(self, arrays: Mapping[str, npt.NDArray[np.floating]]) -> None:
        a = {name: np.asarray(values, np.float32) for name, values in arrays.items()}
        self._waves = a["waves"]
        self._layers = [
            (a[f"layer{i}"].reshape(len(a[f"layer{i}"]), -1), a[f"layer{i}_bias"][:, None], stride)
            for i, stride in enumerate(_STRIDES)
        ]
        self._in, self._back, self._bias = a["memory_in"], a["memory_back"], a["memory_bias"]
        self._answer, self._answer_bias = a["answer"].ravel(), a["answer_bias"].ravel()
        self.reset()

    @classmethod
    def load(cls, path: Path) -> SileroDetector:
        with np.load(path, allow_pickle=False) as arrays:
            return cls(arrays)

    def reset(self) -> None:
        self._said = np.zeros(len(self._back[0]), np.float32)
        self._kept = np.zeros_like(self._said)

    def read(self, piece: Samples) -> float:
        padded = np.pad(piece, _MARGIN, mode="reflect")
        parts = self._waves @ np.stack([padded[at : at + _WAVE] for at in _STARTS], axis=1)
        x = np.hypot(*np.split(parts, 2))
        for weights, bias, stride in self._layers:
            wide = np.pad(x, ((0, 0), (1, 1)))
            seen = [wide[:, at : at + 3].ravel() for at in range(0, wide.shape[1] - 2, stride)]
            x = np.maximum(weights @ np.stack(seen, axis=1) + bias, 0)
        take, keep, new, tell = np.split(self._in @ x[:, 0] + self._back @ self._said + self._bias, 4)
        self._kept = _squash(keep) * self._kept + _squash(take) * np.tanh(new)
        self._said = _squash(tell) * np.tanh(self._kept)
        return float(_squash(self._answer @ np.maximum(self._said, 0) + self._answer_bias)[0])
