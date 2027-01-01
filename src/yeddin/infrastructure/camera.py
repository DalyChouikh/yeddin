"""Webcam adapter (OpenCV) implementing the ``FrameSource`` port."""

from __future__ import annotations

import logging
import os
import struct
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import TracebackType
from typing import cast

# On a Mac, OpenCV would ask for the camera from the wrong thread and fail; the app asks (yeddin.ui.access).
os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")

import cv2

from yeddin.core.settings import CameraBackend, CameraSettings
from yeddin.domain.ports import FrameSourceError, ImageArray

log = logging.getLogger(__name__)

_BACKENDS: dict[CameraBackend, int] = {
    CameraBackend.AUTO: {"linux": cv2.CAP_V4L2, "darwin": cv2.CAP_AVFOUNDATION}.get(sys.platform, cv2.CAP_ANY),
    CameraBackend.DSHOW: cv2.CAP_DSHOW,
    CameraBackend.MSMF: cv2.CAP_MSMF,
}
_WHERE_TO_ALLOW = {
    "win32": "allowed in Windows privacy settings",
    "darwin": "allowed under Privacy & Security, Camera",
}.get(sys.platform, "allowed for your user")


_AGAIN_S = 0.0, 0.5  # the waits before a camera that was just closed is opened again


class CameraError(FrameSourceError):
    """The camera could not be opened or stopped delivering frames."""


def linux_cameras(folder: Path = Path("/dev")) -> list[int]:
    """The numbers of the devices that give pictures. A webcam also has devices for its metadata, and those numbers
    would look like cameras that don't work."""
    if sys.platform != "linux":
        return []
    import fcntl

    querycap, video_capture = 0x80685600, 0x1  # VIDIOC_QUERYCAP, V4L2_CAP_VIDEO_CAPTURE
    found = []
    for number in sorted(int(p.name[5:]) for p in folder.glob("video*") if p.name[5:].isdigit()):
        try:
            fd = os.open(folder / f"video{number}", os.O_RDWR | os.O_NONBLOCK)
        except OSError as exc:
            log.info("Camera device %d: %s", number, exc)
            continue
        try:
            # struct v4l2_capability: driver, card and bus names, version, capabilities of all and of this device
            capability = fcntl.ioctl(fd, querycap, bytes(104))
            if struct.unpack_from("@I", capability, 88)[0] & video_capture:
                found.append(number)
        except OSError:
            log.debug("Device %d is no camera", number)
        finally:
            os.close(fd)
    return found


class OpenCVCamera:
    """Reads BGR frames from a local camera. Use as a context manager or call ``open``/``close``."""

    def __init__(self, settings: CameraSettings) -> None:
        self._settings = settings
        self._capture: cv2.VideoCapture | None = None
        self._description = f"Camera {settings.index}"
        self._rate = 0.0

    def open(self) -> None:
        if self._capture is not None:
            return
        s = self._settings
        index = s.index
        if sys.platform == "linux" and index < len(cameras := linux_cameras()):
            index = cameras[index]
        capture = cv2.VideoCapture(index, _BACKENDS[s.backend])
        if not capture.isOpened():
            capture.release()
            raise CameraError(
                f"Camera {s.index + 1} could not be opened. Check that it is connected, "
                f"{_WHERE_TO_ALLOW}, and not used by another app."
            )
        if sys.platform == "linux":
            # Uncompressed, many webcams give 10 pictures a second above 640x480.
            capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*"MJPG"))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, s.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, s.height)
        capture.set(cv2.CAP_PROP_FPS, s.fps)
        # Keep only the newest frame, for lower latency. Linux's driver fills one while the other is read.
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 2 if sys.platform == "linux" else 1)
        self._capture = capture
        self._describe(capture)
        log.info("Opened %s", self._description)

    def resize(self, width: int, height: int) -> None:
        """Opens the camera again: that works everywhere. Changing the size of a running one doesn't. Windows refuses
        it, and OpenCV doesn't notice (docs/DIFFICULTIES.md, 2027-01-01)."""
        self._settings = replace(self._settings, width=width, height=height)
        self.close()
        for wait_s in _AGAIN_S:
            time.sleep(wait_s)
            try:
                self.open()
            except CameraError as exc:
                log.warning("%s", exc)  # it may need a moment after it was closed
            else:
                return
        self.open()

    def _describe(self, capture: cv2.VideoCapture) -> None:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self._rate = capture.get(cv2.CAP_PROP_FPS)
        backend = capture.getBackendName()
        self._description = f"Camera {self._settings.index} · {width}×{height} · {self._rate:.0f} fps · {backend}"

    def read(self) -> ImageArray | None:
        if self._capture is None:
            raise CameraError("Camera is not open")
        try:
            ok, frame = self._capture.read()
        except cv2.error as exc:  # a picture that OpenCV can't read isn't the end: the next one may be fine
            log.warning("A picture was lost: %s", " ".join(str(exc).split()))
            return None
        return cast(ImageArray, frame) if ok else None

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
            log.info("Closed camera %d", self._settings.index)

    @property
    def description(self) -> str:
        return self._description

    @property
    def rate(self) -> float:
        return self._rate

    def __enter__(self) -> OpenCVCamera:
        self.open()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()
