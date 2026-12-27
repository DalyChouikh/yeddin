"""Runs Yeddin's trained gesture models with NumPy.

The models are trained with Keras (notebooks/train_gestures.ipynb), which saves each one as an ``.npz`` file: the
layer list, their weights, and a self-check, i.e. sample inputs with the outputs Keras gave for them. Loading a model
runs the self-check and refuses the model if the outputs differ, so a wrong layer implementation or a damaged file
can't reach the app.

A file can hold several networks of the same shape, trained with different random seeds (format 2); the model's
answer is the average of theirs. Two trainings on the same data gave very different swipe results (cued swipes found
58/64 and 63/64, detected swipes that were asked for 73% and 62%), so one network's answer depends on luck; their
average was better than either on the second share (docs/DIFFICULTIES.md).

Why NumPy and not a model runtime: the models are small (tens of thousands of weights) and use a handful of layer
types, so their forward pass is a few array operations. LiteRT would add ~43 MB of libraries and needs the
Microsoft Visual C++ runtime, which not every PC has (see docs/DIFFICULTIES.md).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

FORMAT = 2  # 2: several networks whose outputs are averaged; 1: one network
_READABLE_FORMATS = (1, 2)
#: Largest difference allowed between our outputs and Keras's on the self-check samples (probabilities).
CHECK_TOLERANCE = 1e-4

FloatArray = npt.NDArray[np.float32]
Layer = Callable[[FloatArray], FloatArray]


class ModelError(Exception):
    """The model file is missing, damaged, unsupported, or fails its self-check."""


def _activation(name: str) -> Callable[[FloatArray], FloatArray]:
    if name == "linear":
        return lambda x: x
    if name == "relu":
        return lambda x: np.asarray(np.maximum(x, 0), np.float32)
    if name == "sigmoid":
        return lambda x: np.asarray(1 / (1 + np.exp(-x)), np.float32)
    if name == "softmax":

        def softmax(x: FloatArray) -> FloatArray:
            e = np.exp(x - x.max(axis=-1, keepdims=True))
            return np.asarray(e / e.sum(axis=-1, keepdims=True), np.float32)

        return softmax
    raise ModelError(f"unsupported activation {name!r}")


def _dense(spec: Mapping[str, Any], kernel: FloatArray, bias: FloatArray) -> Layer:
    act = _activation(spec["activation"])
    return lambda x: act(x @ kernel + bias)


def _conv1d(spec: Mapping[str, Any], kernel: FloatArray, bias: FloatArray) -> Layer:
    """Keras Conv1D, channels last. ``kernel``: (size, in, out)."""
    size, stride, dilation = kernel.shape[0], int(spec["strides"]), int(spec["dilation_rate"])
    span = (size - 1) * dilation + 1
    if spec["padding"] not in ("same", "valid") or (spec["padding"] == "same" and stride != 1):
        raise ModelError(f"unsupported Conv1D padding {spec['padding']!r} with strides {stride}")
    act = _activation(spec["activation"])

    def conv(x: FloatArray) -> FloatArray:
        if spec["padding"] == "same":
            left = (span - 1) // 2
            x = np.pad(x, ((0, 0), (left, span - 1 - left), (0, 0)))
        windows = np.lib.stride_tricks.sliding_window_view(x, span, axis=1)[:, ::stride, :, ::dilation]
        return act(np.einsum("nlck,kco->nlo", windows, kernel) + bias)

    return conv


def _conv2d(spec: Mapping[str, Any], kernel: FloatArray, bias: FloatArray) -> Layer:
    """Keras Conv2D, channels last, padding "same". ``kernel``: (height, width, in, out)."""
    size, stride = kernel.shape[0], int(spec["strides"])
    if spec["padding"] != "same" or kernel.shape[1] != size:
        raise ModelError(f"unsupported Conv2D padding {spec['padding']!r}, kernel {kernel.shape[:2]}")
    act = _activation(spec["activation"])
    flat = kernel.transpose(2, 0, 1, 3).reshape(-1, kernel.shape[3])  # as sliding_window_view orders a window

    def pads(length: int) -> tuple[int, int]:
        missing = max((-(-length // stride) - 1) * stride + size - length, 0)
        return missing // 2, missing - missing // 2

    def conv(x: FloatArray) -> FloatArray:
        x = np.pad(x, ((0, 0), pads(x.shape[1]), pads(x.shape[2]), (0, 0)))
        windows = np.lib.stride_tricks.sliding_window_view(x, (size, size), axis=(1, 2))[:, ::stride, ::stride]
        return act(windows.reshape(*windows.shape[:3], -1) @ flat + bias)

    return conv


def _max_pool1d(spec: Mapping[str, Any]) -> Layer:
    size, stride = int(spec["pool_size"]), int(spec["strides"])
    if spec["padding"] != "valid":
        raise ModelError(f"unsupported MaxPooling1D padding {spec['padding']!r}")
    return lambda x: np.lib.stride_tricks.sliding_window_view(x, size, axis=1)[:, ::stride].max(axis=-1)


_WEIGHTED = {"Dense": _dense, "Conv1D": _conv1d, "Conv2D": _conv2d}


def build_layer(spec: Mapping[str, Any], weights: list[FloatArray]) -> Layer:
    kind = spec["type"]
    expected = 2 if kind in _WEIGHTED else 0
    if len(weights) != expected:
        raise ModelError(f"{kind} needs {expected} weight arrays, the file has {len(weights)}")
    if kind in _WEIGHTED:
        return _WEIGHTED[kind](spec, *weights)
    if kind == "MaxPooling1D":
        return _max_pool1d(spec)
    if kind == "GlobalAveragePooling1D":
        return lambda x: x.mean(axis=1)
    if kind == "Flatten":
        return lambda x: x.reshape(len(x), -1)
    if kind == "Dropout":  # only active while training
        return lambda x: x
    raise ModelError(f"unsupported layer {kind!r}")


@dataclass(frozen=True, slots=True)
class GestureModel:
    """A trained classifier: ``predict`` gives one probability per class."""

    name: str
    classes: tuple[str, ...]
    input_shape: tuple[int, ...]
    meta: Mapping[str, Any]
    _members: tuple[tuple[Layer, ...], ...]  # one layer list per network

    @property
    def members(self) -> int:
        """How many networks are averaged."""
        return len(self._members)

    @classmethod
    def load(cls, path: Path) -> GestureModel:
        try:
            with np.load(path) as z:
                arrays = {k: z[k] for k in z.files}
            spec = json.loads(str(arrays.pop("spec")))
            fmt = spec.get("format")
            if fmt not in _READABLE_FORMATS:
                raise ModelError(f"model format {fmt!r}, this Yeddin reads formats {_READABLE_FORMATS}")
            count = 1 if fmt == 1 else int(spec["members"])
            if count < 1:
                raise ModelError(f"{path.name}: no network in the file")
            prefixes = [""] if fmt == 1 else [f"m{m}_" for m in range(count)]
            members = tuple(
                tuple(
                    build_layer(
                        layer, [arrays[f"{prefix}layer{i}_{j}"].astype(np.float32) for j in range(layer["weights"])]
                    )
                    for i, layer in enumerate(spec["layers"])
                )
                for prefix in prefixes
            )
            check_x, check_y = arrays["check_x"].astype(np.float32), arrays["check_y"].astype(np.float32)
            model = cls(path.stem, tuple(spec["classes"]), tuple(spec["input_shape"]), spec, members)
        except ModelError:
            raise
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            raise ModelError(f"{path.name}: unreadable model file ({exc})") from exc
        model._self_check(check_x, check_y)
        return model

    def predict(self, x: FloatArray) -> FloatArray:
        """(N, *input_shape) -> (N, classes) probabilities, averaged over the networks."""
        if x.shape[1:] != self.input_shape:
            raise ValueError(f"{self.name} takes inputs of shape {self.input_shape}, not {x.shape[1:]}")
        x = x.astype(np.float32, copy=False)
        total = np.zeros((len(x), len(self.classes)), np.float32)
        for layers in self._members:
            out = x
            for layer in layers:
                out = layer(out)
            total += out
        return np.asarray(total / len(self._members), np.float32)

    def predict_one(self, x: FloatArray) -> FloatArray:
        return np.asarray(self.predict(x[None])[0], np.float32)

    def _self_check(self, x: FloatArray, expected: FloatArray) -> None:
        try:
            got = self.predict(x)
        except ValueError as exc:
            raise ModelError(f"{self.name}: self-check failed ({exc})") from exc
        if got.shape != expected.shape or len(self.classes) != got.shape[1]:
            raise ModelError(f"{self.name}: self-check output shape {got.shape}, expected {expected.shape}")
        diff = float(np.abs(got - expected).max())
        if not diff <= CHECK_TOLERANCE:
            raise ModelError(f"{self.name}: outputs differ from Keras by {diff:.2g} (> {CHECK_TOLERANCE})")
