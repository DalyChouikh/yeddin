"""The trained gesture models shipped inside the package (``src/yeddin/models``).

They are trained by ``tools/train_poses.py`` and ``tools/train_swipes.py``, on our recordings and on hands of IPN Hand,
and by ``tools/train_touch.py``, on pictures of a 3-D hand (docs/DATASET.md). The speech detector is Silero's.
``yeddin_models.json`` says from what each was made. Each file is checked against a pinned SHA-256
before it is loaded, then ``GestureModel.load`` runs its own self-check (its outputs against Keras's), so neither a
damaged file nor a swapped one reaches the app. Replacing a model means replacing the file and its hash here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import as_file, files
from pathlib import Path

from yeddin.infrastructure.gesture_model import GestureModel, ModelError
from yeddin.infrastructure.model_store import ModelStoreError, sha256_of
from yeddin.infrastructure.speech_detector import SileroDetector
from yeddin.infrastructure.touch_model import TouchModel


@dataclass(frozen=True, slots=True)
class BundledModel:
    filename: str
    sha256: str


POSE_MODEL = BundledModel("yeddin_pose.npz", "2a76411eb89c2105d8f226ffaeec6b5a948ce067096d4e543c3b283407c10e67")
MOTION_MODEL = BundledModel("yeddin_motion.npz", "42a7b1dd04edbf4322f942c953de4c402fe0737cb085be05ec315e3e38de1c38")
TOUCH_MODEL = BundledModel("yeddin_touch.npz", "8742e53c7f858b2ae53900c6d8f3251cf8482d759c61ad1fd92d0151b9a55256")
SPEECH_DETECTOR = BundledModel("silero_vad.npz", "144c7d9c54cb004f60abf16965e7e35454ee53a20c187b9365b772e111217da9")


def load_bundled(model: BundledModel) -> GestureModel:
    """Load one of the shipped models; ``ModelStoreError`` if it is missing, altered or fails its self-check."""
    return _load(model, GestureModel.load)


def load_touch(model: BundledModel | None = None) -> TouchModel:
    """The same for the one that sees whether the thumb touches the index."""
    return _load(model or TOUCH_MODEL, TouchModel.load)


def load_speech_detector() -> SileroDetector:
    return _load(SPEECH_DETECTOR, SileroDetector.load)


def _load[M](model: BundledModel, load: Callable[[Path], M]) -> M:
    with as_file(files("yeddin") / "models" / model.filename) as path:
        if not path.is_file():
            raise ModelStoreError(f"The model {model.filename} is missing from the installation")
        if sha256_of(path) != model.sha256:
            raise ModelStoreError(f"The model {model.filename} does not match its expected SHA-256")
        try:
            return load(path)
        except ModelError as exc:
            raise ModelStoreError(f"The model {model.filename} could not be loaded: {exc}") from exc
