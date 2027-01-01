"""What helps somebody far from the camera beside the zoom itself: a camera that can give larger pictures, and where a
face is."""

import numpy as np
import pytest

from yeddin import bootstrap
from yeddin.application.detail import LARGE
from yeddin.application.framing import WHOLE, View
from yeddin.core.settings import CameraSettings, Settings
from yeddin.infrastructure import camera as camera_module
from yeddin.infrastructure.bundled_models import load_face_finder
from yeddin.infrastructure.camera import CameraError, OpenCVCamera


# ------------------------------------------------------------------------------------------------- the camera
class Capture:
    """OpenCV's camera on Windows: it says yes to another size while it runs, and then can't read the next picture."""

    opened = 0
    busy = 0  # so many times it can't be opened

    def __init__(self, *_args):
        type(self).opened += 1
        self.works = type(self).busy == 0
        type(self).busy = max(type(self).busy - 1, 0)
        self.values, self.runs, self.broken = {}, False, False

    def isOpened(self):
        return self.works

    def set(self, what, value):
        size = what in (camera_module.cv2.CAP_PROP_FRAME_WIDTH, camera_module.cv2.CAP_PROP_FRAME_HEIGHT)
        self.broken |= size and self.runs and self.values.get(what) != value
        self.values[what] = value
        return True

    def get(self, what):
        return float(self.values.get(what, 0))

    def getBackendName(self):
        return "MSMF"

    def read(self):
        self.runs = True
        if self.broken:
            raise camera_module.cv2.error("(-215:Assertion failed) _step >= minstep in function 'cv::Mat::Mat'")
        return True, np.zeros((4, 4, 3), np.uint8)

    def release(self): ...


@pytest.fixture
def capture(monkeypatch):
    Capture.opened = Capture.busy = 0
    monkeypatch.setattr(camera_module.cv2, "VideoCapture", Capture)
    monkeypatch.setattr(camera_module, "_AGAIN_S", (0.0, 0.01))
    return Capture


def test_another_size_opens_the_camera_again(capture):
    """Version 1.10.0 stopped here on a real PC: the size was changed while the camera ran."""
    with OpenCVCamera(CameraSettings()) as camera:
        assert camera.read() is not None
        before = capture.opened
        camera.resize(*LARGE)
        assert capture.opened == before + 1
        assert "1280×720" in camera.description
        assert all(camera.read() is not None for _ in range(5))


def test_a_camera_that_was_just_closed_may_need_a_moment(capture):
    with OpenCVCamera(CameraSettings()) as camera:
        capture.busy = 2
        camera.resize(*LARGE)
        assert camera.read() is not None
        capture.busy = 9
        with pytest.raises(CameraError):
            camera.resize(640, 480)


def test_a_picture_that_cant_be_read_is_only_one_lost(capture, caplog):
    with OpenCVCamera(CameraSettings()) as camera:
        camera._capture.broken = True
        assert camera.read() is None
        assert "A picture was lost" in caplog.text
        camera._capture.broken = False
        assert camera.read() is not None


def test_a_camera_that_was_used_from_far_away_begins_with_large_pictures(capture, monkeypatch):
    """And with the part of them that its small ones show, so that near the camera everything is as before."""
    monkeypatch.setattr(bootstrap, "build_tracker", lambda *_: None)
    views = {}
    for far_aspect in (0.0, 4 / 3):
        settings = Settings(camera=CameraSettings(far_aspect=far_aspect))
        engine = bootstrap.build_engine(settings, None)
        engine.start()
        size = engine._source._capture.values
        wide, high = size[camera_module.cv2.CAP_PROP_FRAME_WIDTH], size[camera_module.cv2.CAP_PROP_FRAME_HEIGHT]
        frame = np.zeros((high, wide, 3), np.uint8)
        views[wide, high] = engine._framing.look(0, frame, idle=False, awake=False)
    assert views == {(640, 480): WHOLE, LARGE: View(0.125, 0, 0.75, 1)}


# ------------------------------------------------------------------------------------------------- the faces
def test_the_face_finder_loads_and_sees_no_face_in_an_empty_picture():
    faces = load_face_finder()
    noise = np.random.default_rng(0).integers(0, 255, (480, 640, 3), np.uint8)
    for picture in (np.zeros((480, 640, 3), np.uint8), noise, noise[:90, :120]):
        for closely in (False, True):
            assert faces.find(picture, closely=closely) == ()


@pytest.mark.parametrize(
    ("camera", "quickly", "closely"),
    [((640, 480), (320, 240), (640, 480)), ((1280, 720), (427, 240), (853, 480))],
)
def test_a_wide_picture_doesnt_make_faces_smaller(camera, quickly, closely):
    faces = load_face_finder()
    for how, size in ((False, quickly), (True, closely)):
        faces.find(np.zeros((camera[1], camera[0], 3), np.uint8), closely=how)
        assert tuple(faces._network.getInputSize()) == size
