"""The camera, on a thread of its own: first only the picture, then one part of the session, then the file."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QImage

import yeddin
from yeddin.application.engine import FrameResult
from yeddin.bootstrap import build_engine
from yeddin.core.paths import models_dir
from yeddin.core.settings import Settings
from yeddin.domain.hand import Hand
from yeddin.domain.ports import FrameSourceError, ImageArray
from yeddin.infrastructure.model_store import HAND_LANDMARKER, ModelStoreError
from yeddin.ui.worker import to_qimage
from yeddin_recorder.guide import Guide, View
from yeddin_recorder.keeping import Notebook

log = logging.getLogger(__name__)

HIDDEN_EVERY_MS = 250  # how often the window hears from a part that shows no picture


class Engine(Protocol):
    both_hands: bool

    @property
    def source_description(self) -> str: ...
    def start(self) -> None: ...
    def step(self) -> FrameResult | None: ...
    def close(self) -> None: ...


class Look(Protocol):
    def update(self, rgb: ImageArray, now: int, *, found: bool, searched: bool) -> Hand | None: ...
    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class Devices:
    """Yeddin's own tracking and the second look. Tests put a simulated person in their place."""

    engine: Callable[[Settings], Engine] = build_engine
    look: Callable[[Settings], Look] | None = None


def second_look(settings: Settings) -> Look:
    from yeddin_recorder.second_look import SecondLook

    shipped = Path(yeddin.__file__).parent / "models" / HAND_LANDMARKER.filename
    model = shipped if shipped.is_file() else models_dir() / HAND_LANDMARKER.filename
    return SecondLook(model, settings.tracking, mirrored=settings.camera.mirror)


REAL = Devices(look=second_look)


@dataclass(frozen=True, slots=True, eq=False)
class Shown:
    image: QImage | None
    hands: tuple[Hand, ...]
    dark: bool
    view: View | None


@dataclass(frozen=True, slots=True)
class Part:
    guide: Guide
    notebook: Notebook
    save: Callable[[str], Path]  # called with the camera's description once the part is over
    pictures: bool = True  # whether the window shows the camera


class CameraWorker(QObject):
    """Lives on a ``QThread``. Its methods, except ``run``, may be called from any thread."""

    shown = Signal(object)  # Shown
    opened = Signal()
    kept = Signal(object)  # the path of the file: the part is over
    failed = Signal(str)  # in English, for the user
    broke = Signal()  # by a mistake of ours; the log has it
    ended = Signal()  # always, and last

    def __init__(self, settings: Settings, devices: Devices) -> None:
        super().__init__()
        self._settings, self._devices = settings, devices
        self._stop, self._window_ready = threading.Event(), threading.Event()
        self._window_ready.set()
        self.part: Part | None = None
        self._told = 0

    def stop(self) -> None:
        self._stop.set()

    def begin(self, part: Part) -> None:
        self.part = part

    def hand_is_up(self) -> None:
        if self.part is not None:
            self.part.guide.hand_is_up()

    def answer(self, *, again: bool) -> None:
        if self.part is not None:
            self.part.guide.answer(again=again)

    def end_here(self) -> None:
        if self.part is not None:
            self.part.guide.end_here()

    def consumed(self) -> None:
        self._window_ready.set()

    @Slot()
    def run(self) -> None:
        try:
            self._run()
        except (FrameSourceError, ModelStoreError) as exc:
            log.error("%s", exc)
            self.failed.emit(str(exc))
        except Exception:  # also when no folder takes the file
            log.exception("The recorder stopped")
            self.broke.emit()
        finally:
            self.ended.emit()

    def _run(self) -> None:
        engine = self._devices.engine(self._settings)
        look = None
        try:
            look = self._devices.look(self._settings) if self._devices.look is not None else None
            engine.start()
            log.info("%s", engine.source_description)
            self.opened.emit()
            while not self._stop.is_set():
                frame = engine.step()
                if frame is not None and self._keep(engine, frame, look):
                    break
            camera = engine.source_description
        finally:
            engine.close()  # before the file is written: the camera's light goes out at once
            if look is not None:
                look.close()
        if (part := self.part) is not None and part.guide.over:
            self.kept.emit(part.save(camera))

    def _keep(self, engine: Engine, frame: FrameResult, look: Look | None) -> bool:
        """True when the part is over. Until one begins, nothing is kept."""
        now, hands, part = frame.tracking.timestamp_ms, frame.tracking.hands, self.part
        if part is not None:
            segment = part.guide.update(now, hands, dark=frame.needs_light)
            searched = bool(hands) or frame.tracking.inference_ms > 0
            seen = None if look is None else look.update(frame.frame_rgb, now, found=bool(hands), searched=searched)
            part.notebook.add(frame, segment, seen)
            engine.both_hands = not part.guide.task.asleep  # as Yeddin: it costs time, which the file should show
        self._show(frame, part, now)
        return part is not None and part.guide.over

    def _show(self, frame: FrameResult, part: Part | None, now: int) -> None:
        pictures = part is None or part.pictures
        if not self._window_ready.is_set() or (not pictures and now - self._told < HIDDEN_EVERY_MS):
            return
        self._window_ready.clear()
        self._told = now
        self.shown.emit(
            Shown(
                image=to_qimage(frame.frame_rgb) if pictures else None,
                hands=frame.tracking.hands if pictures else (),
                dark=frame.needs_light,
                view=None if part is None else part.guide.view(),
            )
        )
