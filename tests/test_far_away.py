"""What helps somebody far from the camera beside the zoom itself: larger pictures, and where a face is."""

import numpy as np
import pytest

from yeddin.application.detail import LARGE, Detail
from yeddin.core.settings import CameraSettings
from yeddin.domain.ports import FrameSourceError
from yeddin.infrastructure import camera as camera_module
from yeddin.infrastructure.bundled_models import load_face_finder
from yeddin.infrastructure.camera import OpenCVCamera

SMALL = 640, 480


class Source:
    """A camera that needs ``large_ms`` for a large picture and 33 ms for a small one."""

    description, rate = "a camera", 30.0

    def __init__(self, large_ms=33, refuses=False):
        self.size, self.sizes = SMALL, []
        self.large_ms, self.refuses = large_ms, refuses

    def resize(self, width, height):
        self.sizes.append((width, height))
        if self.refuses and (width, height) == LARGE:
            raise FrameSourceError("no such size")
        self.size = width, height

    def every(self):
        return self.large_ms if self.size == LARGE else 33


class Watched:
    def __init__(self, source, small=SMALL):
        self.source, self.detail, self.now = source, Detail(source, small), 0

    def for_(self, seconds, closeness, alone_ms=5000):
        end = self.now + seconds * 1000
        while self.now < end:
            self.now += self.source.every()
            self.detail.update(self.now, closeness, alone_ms=alone_ms)
        return self.detail.large


def test_large_pictures_come_for_somebody_far_away_and_go_with_them():
    camera = Watched(Source())
    assert not camera.for_(20, 1.0)
    assert not camera.for_(20, 1.2), "near enough for the small ones"
    assert not camera.for_(5, 3.0, alone_ms=0), "not while a hand is in use"
    assert camera.for_(1, 3.0)
    assert camera.for_(60, 3.0)
    assert camera.for_(9, 1.0), "maybe only a step forward"
    assert camera.for_(20, 1.0, alone_ms=0)
    assert not camera.for_(1, 1.0)
    assert camera.source.sizes == [LARGE, SMALL]


@pytest.mark.parametrize(("source", "sizes"), [(Source(large_ms=100), 2), (Source(refuses=True), 2)])
def test_a_camera_that_is_slow_with_them_or_has_none_keeps_the_small_ones(source, sizes):
    camera = Watched(source)
    assert not camera.for_(30, 3.0)
    assert camera.source.sizes == [LARGE, SMALL]
    assert len(camera.source.sizes) == sizes, "it tries only once"


def test_a_camera_that_is_slow_anyway_may_be_large():
    """In the dark, a camera takes 15 pictures a second whatever their size."""
    source = Source(large_ms=66)
    source.every = lambda: 66
    assert Watched(source).for_(30, 3.0)


def test_who_has_chosen_large_pictures_keeps_them():
    camera = Watched(Source(), small=(1920, 1080))
    assert not camera.for_(30, 3.0)
    assert camera.source.sizes == []


# ------------------------------------------------------------------------------------------------- the camera
class Capture:
    """OpenCV's camera: ``stops`` sending once its size is changed."""

    opened = 0
    stops = False

    def __init__(self, *_args):
        type(self).opened += 1
        self.values, self.changed = {}, False

    def isOpened(self):
        return True

    def set(self, what, value):
        self.changed = self.values.get(what, value) != value
        self.values[what] = value
        return True

    def get(self, what):
        return float(self.values.get(what, 0))

    def getBackendName(self):
        return "TEST"

    def read(self):
        if self.stops and self.changed:
            return False, None
        return True, np.zeros((4, 4, 3), np.uint8)

    def release(self): ...


@pytest.fixture
def capture(monkeypatch):
    Capture.opened, Capture.stops = 0, False
    monkeypatch.setattr(camera_module.cv2, "VideoCapture", Capture)
    monkeypatch.setattr(camera_module, "_PATIENCE_S", 0.05)
    return Capture


def test_the_size_changes_without_opening_the_camera_again(capture):
    with OpenCVCamera(CameraSettings()) as camera:
        before = capture.opened
        camera.resize(*LARGE)
        assert capture.opened == before
        assert "1280×720" in camera.description
        assert camera.read() is not None


def test_a_camera_that_stops_because_of_it_is_opened_again(capture):
    with OpenCVCamera(CameraSettings()) as camera:
        before = capture.opened
        capture.stops = True
        camera._capture.values[camera_module.cv2.CAP_PROP_FPS] = 1  # so that the last change counts
        camera.resize(*LARGE)
        assert capture.opened > before
        assert "1280×720" in camera.description


# ------------------------------------------------------------------------------------------------- the faces
def test_the_face_finder_loads_and_sees_no_face_in_an_empty_picture():
    faces = load_face_finder()
    noise = np.random.default_rng(0).integers(0, 255, (480, 640, 3), np.uint8)
    for picture in (np.zeros((480, 640, 3), np.uint8), noise, noise[:90, :120]):
        for closely in (False, True):
            assert faces.find(picture, closely=closely) == ()
