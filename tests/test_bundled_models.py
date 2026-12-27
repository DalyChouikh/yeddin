"""The trained models shipped with the app load, pass their self-check, and are refused when altered."""

import shutil

import numpy as np
import pytest

from yeddin.application.gesture_recognition import NONE, SWIPE_POSES
from yeddin.infrastructure import bundled_models
from yeddin.infrastructure.bundled_models import (
    MOTION_MODEL,
    POSE_MODEL,
    TOUCH_MODEL,
    BundledModel,
    load_bundled,
    load_touch,
)
from yeddin.infrastructure.model_store import ModelStoreError


def test_the_shipped_models_load():
    pose, motion = load_bundled(POSE_MODEL), load_bundled(MOTION_MODEL)
    assert set(SWIPE_POSES) <= set(pose.classes)
    assert {"open_palm", "fist", "two_fingers", "thumbs_up", "thumbs_down"} <= set(pose.classes)
    assert NONE in motion.classes
    assert {"swipe_left", "swipe_right", "swipe_up", "swipe_down"} <= set(motion.classes)


def test_the_model_that_sees_touching_fingertips_loads():
    touch = load_touch()
    assert 0 <= touch.read(np.zeros((480, 640, 3), np.uint8), np.full((21, 3), 0.5, np.float32), flipped=False) <= 1
    with pytest.raises(ModelStoreError, match="SHA-256"):
        load_touch(BundledModel(TOUCH_MODEL.filename, "0" * 64))


def test_the_swipe_models_check_of_itself_sees_every_answer():
    with np.load(str(bundled_models.files("yeddin") / "models" / MOTION_MODEL.filename)) as z:
        assert set(z["check_y"].argmax(axis=1)) == set(range(len(load_bundled(MOTION_MODEL).classes)))


def test_an_altered_or_missing_model_is_refused(tmp_path, monkeypatch):
    package = tmp_path / "yeddin"
    shutil.copytree(bundled_models.files("yeddin") / "models", package / "models")  # type: ignore[arg-type]
    monkeypatch.setattr(bundled_models, "files", lambda _name: package)
    assert load_bundled(POSE_MODEL).classes  # the copy is fine
    with pytest.raises(ModelStoreError, match="SHA-256"):
        load_bundled(BundledModel(POSE_MODEL.filename, "0" * 64))
    with pytest.raises(ModelStoreError, match="missing"):
        load_bundled(BundledModel("nope.npz", POSE_MODEL.sha256))
