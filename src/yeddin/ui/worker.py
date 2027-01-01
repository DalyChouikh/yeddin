"""Runs a Yeddin session on a background thread and hands frames to the GUI without ever blocking it."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QImage

from yeddin.application.gesture_control import ControlState, GestureController
from yeddin.application.practice import PracticeOutput, practice_settings
from yeddin.application.session import Session, SessionFrame
from yeddin.bootstrap import build_controller, build_session
from yeddin.core.settings import Settings
from yeddin.domain.ports import ControlNotAllowedError, FrameSourceError, ImageArray
from yeddin.infrastructure.model_store import DamagedError, DiskFullError, ModelStoreError, PausedError

log = logging.getLogger(__name__)

_NO_MODEL = {
    DamagedError: "A part of Yeddin is missing or damaged. Install Yeddin again.",
    DiskFullError: "The disk is full",
}
_NOT_DOWNLOADED = "The hand model could not be downloaded. Check your connection."  # only from the source


@dataclass(frozen=True, slots=True, eq=False)
class FramePacket:
    image: QImage
    frame: SessionFrame


def to_qimage(rgb: ImageArray) -> QImage:
    """Wrap an RGB array and deep-copy it, so the QImage stays valid after the array is reused."""
    height, width, _ = rgb.shape
    return QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()


def _controller(settings: Settings, practice: PracticeOutput | None) -> GestureController:
    if practice is None:
        return build_controller(settings)
    return build_controller(practice_settings(settings), practice, practice)


class TrackingWorker(QObject):
    """Lives on a ``QThread``. ``stop``, ``frame_consumed``, ``go_to`` and the ``set_…`` methods may be called from
    any thread; ``finished`` is emitted exactly once.

    With ``practice``, what the hand does goes there and not to the computer, also while control is switched off.

    Back-pressure: a frame is only sent to the GUI after it called ``frame_consumed()``, so if painting is ever
    slower than the camera, frames are dropped for display. The mouse controller still runs on every frame.
    """

    frame_ready = Signal(object)  # FramePacket
    status_changed = Signal(str)
    failed = Signal(str)
    refused = Signal(object)  # ControlNotAllowedError
    used_from_afar = Signal(float)  # ``CameraSettings.far_aspect``
    finished = Signal()

    def __init__(self, settings: Settings, control_enabled: bool, practice: PracticeOutput | None = None) -> None:
        super().__init__()
        self._settings = settings
        self._control_enabled = control_enabled
        self._practice = practice
        self._session: Session | None = None
        self._stop = threading.Event()
        self._new_control: tuple[Settings, PracticeOutput | None, ControlState | None] | None = None
        self._gui_ready = threading.Event()
        self._gui_ready.set()

    def stop(self) -> None:
        self._stop.set()

    def frame_consumed(self) -> None:
        self._gui_ready.set()

    def set_control_enabled(self, enabled: bool) -> None:
        self._control_enabled = enabled
        if (session := self._session) is not None:
            session.set_control_enabled(enabled or self._practice is not None)

    def set_speaking(self, speaking: bool) -> None:
        if (session := self._session) is not None:
            session.set_speaking(speaking)

    def set_presenting(self, presenting: bool) -> None:
        if (session := self._session) is not None:
            session.set_presenting(presenting)

    def set_control(
        self, settings: Settings, practice: PracticeOutput | None = None, state: ControlState | None = None
    ) -> None:
        """Use other control settings from the next frame on, without stopping the camera, and begin in ``state``."""
        self._new_control = settings, practice, state

    def go_to(self, state: ControlState) -> None:
        if (session := self._session) is not None:
            session.go_to(state)

    def _replace_control(self, session: Session) -> None:
        if (new := self._new_control) is None:
            return
        self._new_control = None
        settings, practice, state = new
        session.replace_control(_controller(settings, practice))
        self._practice = practice
        session.set_control_enabled(self._control_enabled or practice is not None)
        if state is not None:
            session.go_to(state)

    @Slot()
    def run(self) -> None:
        try:
            self.status_changed.emit("Getting ready")
            practice = self._practice
            settings = self._settings if practice is None else practice_settings(self._settings)
            session = build_session(settings, progress=self._report_download, pointer=practice, keys=practice)
            self._session = session  # publish first, then apply: no lost update from set_control_enabled
            session.set_control_enabled(self._control_enabled or practice is not None)
            if self._stop.is_set():
                session.close()
                return
            self.status_changed.emit("Opening the camera")
            with session:
                log.info("Tracking from %s", session.source_description)
                told = False
                while not self._stop.is_set():
                    self._replace_control(session)
                    frame = session.step()
                    if not told and session.far_aspect > 0:
                        told = True
                        self.used_from_afar.emit(session.far_aspect)
                    if frame is not None and self._gui_ready.is_set():
                        self._gui_ready.clear()
                        self.frame_ready.emit(FramePacket(to_qimage(frame.frame.frame_rgb), frame))
        except PausedError:
            log.info("Stopped before the hand model had arrived")
        except ControlNotAllowedError as exc:
            log.warning("%s", exc)
            self.refused.emit(exc)
        except FrameSourceError as exc:
            log.error("%s", exc)
            self.failed.emit(str(exc))
        except ModelStoreError as exc:
            log.error("%s", exc)
            self.failed.emit(next((said for kind, said in _NO_MODEL.items() if isinstance(exc, kind)), _NOT_DOWNLOADED))
        except Exception:
            log.exception("Tracking stopped by an unexpected error")
            self.failed.emit("Something went wrong. The log file has the details.")
        finally:
            self._session = None
            self.finished.emit()

    def _report_download(self, done: int, total: int) -> None:
        if self._stop.is_set():
            raise PausedError
        if total:
            self.status_changed.emit(f"Downloading the hand model, {100 * done // total}%")
