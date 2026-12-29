"""What the window shows and what its buttons do. The pages are in ``qml/Main.qml``."""

from __future__ import annotations

import logging
import platform
import random
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, replace
from datetime import datetime
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import Property, QObject, QPointF, QStandardPaths, QThread, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow

import yeddin.ui.items  # noqa: F401 - registers the items painted in Python with QML
import yeddin_recorder.moving_hand  # noqa: F401 - this one too
from yeddin.core.settings import Settings
from yeddin.domain.hand import Hand, Handedness, Landmark
from yeddin.ui.access import DENIED, with_camera_access
from yeddin.ui.app import _log_qml, in_sight
from yeddin.ui.language import LANGUAGES, Translator, say
from yeddin.ui.title_bar import TitleBar
from yeddin_recorder import MAKER, NAME, UPLOAD, __version__
from yeddin_recorder.guide import LYING, ORDINARY, SEGMENTS, SITTING, Guide, Task, View, shuffled
from yeddin_recorder.keeping import Notebook
from yeddin_recorder.worker import REAL, CameraWorker, Devices, Part, Shown

log = logging.getLogger(__name__)

STOP_TIMEOUT_MS = 10_000  # writing the file is part of it
CAMERAS = 5  # numbers to try


class Page(StrEnum):
    WELCOME = "welcome"
    QUESTIONS = "questions"
    CAMERA = "camera"
    GUIDE = "guide"
    ORDINARY = "ordinary"
    MORE = "more"
    DONE = "done"
    ERROR = "error"


class Kind(StrEnum):
    SITTING = "sitting"
    LYING = "lying"
    ORDINARY = "ordinary"


TASKS: dict[Kind, tuple[Task, ...]] = {Kind.SITTING: SITTING, Kind.LYING: LYING, Kind.ORDINARY: ORDINARY}

ABOUT = (
    "This file was made with the Yeddin recorder. It is for %1, who makes Yeddin and studies it with an AI assistant.",
    "It holds the points of your hand, 21 for each picture of the camera. It holds no picture and no sound.",
    "It also holds what is written below, and how each step went.",
    "The recorder sent it to nobody. You can delete it whenever you like.",
    "If you change your mind after sending it, ask %1 to delete it.",
)


def folders() -> list[Path]:
    """Where the file goes: the first of these that takes it. Windows can keep new programs off the desktop."""
    place = QStandardPaths.StandardLocation
    return [
        Path(folder)
        for kind in (place.DesktopLocation, place.DownloadLocation, place.HomeLocation)
        if (folder := QStandardPaths.writableLocation(kind)) and Path(folder).is_dir()
    ]


def keep_in(places: Sequence[Path], save: Callable[[Path], Path]) -> Path:
    for place in places:
        try:
            return save(place)
        except OSError as exc:
            log.warning("Nothing can be saved in the folder %s: %s", place.name, exc.strerror)
    raise OSError("no folder takes the file")


class Recorder(QObject):
    """The session, for ``Main.qml``. It is also the ``feed`` of the camera's picture and of the lines over it."""

    pageChanged = Signal()
    answersChanged = Signal()
    viewChanged = Signal()
    frameChanged = Signal()
    lightChanged = Signal()
    languageChanged = Signal()
    fileChanged = Signal()
    partOver = Signal()

    def __init__(
        self,
        language: str,
        devices: Devices = REAL,
        places: Callable[[], Sequence[Path]] = folders,
        log_text: Callable[[], str] = lambda: "",
        upload_to: str = UPLOAD,
    ) -> None:
        super().__init__()
        self._language, self._devices, self._places, self._log_text = language, devices, places, log_text
        self._upload_to = upload_to
        self.at, self._message, self._kind = Page.WELCOME, "", Kind.SITTING
        self._hand, self._before = "", ""
        self._camera, self._dark = 0, False
        self.shown_view: View | None = None
        self._started = datetime.now().astimezone()
        self._chance = random.Random()  # noqa: S311 - nobody is to be kept from guessing the order
        self._notebook: Notebook | None = None
        self.kept: Path | None = None
        self._over: dict[Kind, dict[str, Any]] = {}
        self._order: list[str] = []
        self._thread: QThread | None = None
        self.worker: CameraWorker | None = None
        self._again = False  # open the camera once the thread has ended
        self.image: QImage | None = None
        self.hands: tuple[Hand, ...] = ()

    # ------------------------------------------------------------------------------------------- what it shows
    page = Property(str, lambda self: self.at.value, notify=pageChanged)
    message = Property(str, lambda self: self._message, notify=pageChanged)  # in the user's language
    lying = Property(bool, lambda self: self._kind is Kind.LYING, notify=pageChanged)
    hand = Property(str, lambda self: self._hand, notify=answersChanged)
    before = Property(str, lambda self: self._before, notify=answersChanged)
    view = Property(
        dict, lambda self: asdict(self.shown_view) if self.shown_view is not None else {}, notify=viewChanged
    )
    dark = Property(bool, lambda self: self._dark, notify=lightChanged)
    language = Property(str, lambda self: self._language, notify=languageChanged)
    didLying = Property(bool, lambda self: Kind.LYING in self._over, notify=fileChanged)
    didOrdinary = Property(bool, lambda self: Kind.ORDINARY in self._over, notify=fileChanged)
    file = Property(str, lambda self: self.kept.name if self.kept is not None else "", notify=fileChanged)
    onDesktop = Property(
        bool, lambda self: self.kept is None or self.kept.parent == self._places()[0], notify=fileChanged
    )
    folder = Property(str, lambda self: self.kept.parent.name if self.kept is not None else "", notify=fileChanged)
    maker = Property(str, lambda _: MAKER, constant=True)
    canUpload = Property(bool, lambda self: bool(self._upload_to), constant=True)

    def _fingertip(self) -> QPointF:
        """Of the index finger that is asked for, in the picture from 0 to 1; far outside without one."""
        hand = next((hand for hand in self.hands if hand.handedness.value == self._hand), None)
        return QPointF(-9, -9) if hand is None else QPointF(*hand.landmarks[Landmark.INDEX_TIP, :2].tolist())

    fingertip = Property(QPointF, _fingertip, notify=frameChanged)

    def _go(self, page: Page, message: str = "") -> None:
        self.at, self._message = page, message
        self.pageChanged.emit()

    # ------------------------------------------------------------------------------------------- its buttons
    @Slot(str)
    def setLanguage(self, language: str) -> None:
        if language in LANGUAGES and language != self._language:
            self._language = language
            self.languageChanged.emit()

    @Slot()
    def agree(self) -> None:
        self._go(Page.QUESTIONS)

    @Slot(str)
    def setHand(self, hand: str) -> None:
        self._hand = Handedness(hand).value
        self.answersChanged.emit()

    @Slot(str)
    def setBefore(self, answer: str) -> None:
        self._before = answer
        self.answersChanged.emit()

    @Slot()
    def answered(self) -> None:
        self._notebook = Notebook(SEGMENTS, Handedness(self._hand))
        self._prepare(Kind.SITTING)

    @Slot()
    def lieDown(self) -> None:
        self._prepare(Kind.LYING)

    @Slot()
    def leaveRunning(self) -> None:
        self._prepare(Kind.ORDINARY)

    @Slot()
    def otherCamera(self) -> None:
        self._camera = (self._camera + 1) % CAMERAS
        self._prepare(self._kind)

    @Slot()
    def tryAgain(self) -> None:
        self._prepare(self._kind)

    @Slot()
    def begin(self) -> None:
        if self.worker is not None and not self._again:  # not the one that is about to go
            self.worker.begin(self._part())
            self._go(Page.GUIDE)

    @Slot()
    def handIsUp(self) -> None:
        if self.worker is not None:
            self.worker.hand_is_up()

    @Slot(bool)
    def answer(self, again: bool) -> None:
        """Do the step again, or go on."""
        if self.worker is not None:
            self.worker.answer(again=again)

    @Slot()
    def stopHere(self) -> None:
        if self.worker is not None:
            self.worker.end_here()

    @Slot()
    def finish(self) -> None:
        self._go(Page.DONE)

    @Slot()
    def upload(self) -> None:
        """Only opens the page: the user puts the file there."""
        QDesktopServices.openUrl(QUrl(self._upload_to))

    @Slot()
    def showFile(self) -> None:
        if self.kept is None:
            return
        if sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{self.kept}"')  # noqa: S603 - explorer wants just this form
        elif sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/open", "-R", str(self.kept)])  # noqa: S603
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.kept.parent)))

    # ------------------------------------------------------------------------------------------- the camera
    def _prepare(self, kind: Kind) -> None:
        self._kind, self.shown_view = kind, None
        self.image, self.hands = None, ()
        self.viewChanged.emit()
        self.frameChanged.emit()
        self._go(Page.ORDINARY if kind is Kind.ORDINARY else Page.CAMERA)
        self._again = self._thread is not None
        if self._again:
            self._stop()
        else:
            with_camera_access(self, self._open)

    def _open(self, allowed: bool = True) -> None:
        if not allowed:
            self._on_failed(DENIED)
            return
        self._thread = QThread(self)
        self.worker = worker = CameraWorker(self._settings(), self._devices)
        worker.moveToThread(self._thread)
        self._thread.started.connect(worker.run)
        worker.shown.connect(self._on_shown)
        worker.kept.connect(self._on_kept)
        worker.failed.connect(self._on_failed)
        worker.broke.connect(self._on_broke)
        worker.ended.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_finished)
        if self._kind is Kind.ORDINARY:
            worker.begin(self._part())
        self._thread.start()

    def _stop(self) -> None:
        if self.worker is not None:
            self.worker.stop()

    def _settings(self) -> Settings:
        settings = Settings()
        return replace(
            settings,
            camera=replace(settings.camera, index=self._camera),
            control=replace(settings.control, dominant_hand=Handedness(self._hand)),
        )

    def _part(self) -> Part:
        assert self._notebook is not None  # noqa: S101 - made when the questions were answered
        kind, notebook = self._kind, self._notebook
        guide = Guide(
            shuffled(TASKS[kind], self._chance), Handedness(self._hand), lambda step: notebook.discard([step])
        )
        notebook.discard([SEGMENTS.index(task.segment) for task in TASKS[kind]])
        screen = QGuiApplication.primaryScreen()
        size, ratio = screen.size(), screen.devicePixelRatio()
        pixels = round(size.width() * ratio), round(size.height() * ratio)
        save = partial(self._save, kind, guide, notebook, pixels)
        return Part(guide, notebook, save, pictures=kind is not Kind.ORDINARY)

    def _save(self, kind: Kind, guide: Guide, notebook: Notebook, screen: tuple[int, int], camera: str) -> Path:
        """On the camera's thread, which has nothing else to do any more."""
        self._over[kind] = guide.notes
        self._order += list(guide.notes)
        answers = {"hand": self._hand, "used Yeddin before": self._before}
        about = {
            "Made on": f"{self._started:%Y-%m-%d %H:%M}",
            "Hand": self._hand,
            "Used Yeddin before": self._before,
            "Camera": camera,
            "System": platform.platform(),
            "Processor": platform.processor() or platform.machine(),
            "Screen": f"{screen[0]}×{screen[1]}",
            "Language": LANGUAGES[self._language],
            "Parts": ", ".join(self._over),
            "Recorder": __version__,
        }
        meta = {
            "created": self._started.isoformat(timespec="seconds"),
            "complete": True,
            "screen_size": screen,
            "settings": asdict(self._settings()),
            "recorder": {
                "version": __version__, "answers": answers, "about": about, "order": self._order,
                "tasks": {name: note for notes in self._over.values() for name, note in notes.items()},
            },
        }  # fmt: skip
        language = self._language
        text = [say(language, line, MAKER) for line in ABOUT] + ["", *(f"{k}: {v}" for k, v in about.items())]
        name = f"{NAME.split()[0]} recording {self._started:%Y-%m-%d %H.%M}.zip"
        places = [self.kept.parent] if self.kept is not None else self._places()
        return keep_in(places, lambda folder: notebook.save(folder, name, meta, "\r\n".join([*text, ""])))

    # ------------------------------------------------------------------------------------------- from the camera
    @Slot(object)
    def _on_shown(self, shown: Shown) -> None:
        self.image, self.hands = shown.image, shown.hands
        if shown.dark != self._dark:
            self._dark = shown.dark
            self.lightChanged.emit()
        if shown.view != self.shown_view:
            self.shown_view = shown.view
            self.viewChanged.emit()
        self.frameChanged.emit()
        if self.worker is not None:
            self.worker.consumed()

    @Slot(object)
    def _on_kept(self, file: Path) -> None:
        self.kept = file
        self.fileChanged.emit()
        self._go(Page.MORE)
        self.partOver.emit()

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._go(Page.ERROR, say(self._language, message))

    @Slot()
    def _on_broke(self) -> None:
        """Something nobody thought of. The maker can only help with what the log says, so it goes where the file
        would, and the window says so."""
        name = f"{NAME} problem.txt"
        text = self._log_text().replace(str(Path.home()), "~")

        def write(folder: Path) -> Path:
            (folder / name).write_text(text, encoding="utf-8")
            return folder / name

        try:
            keep_in(self._places(), write)
        except OSError:
            log.exception("Not even that")
        self._go(Page.ERROR, say(self._language, "Something went wrong. Please send %1 the file “%2”.", MAKER, name))

    @Slot()
    def _on_thread_finished(self) -> None:
        if self._thread is not None:
            self._thread.wait()
            self._thread.deleteLater()
        self._thread = self.worker = None  # the worker goes with this last reference, on this thread
        self.image, self.hands = None, ()
        self.frameChanged.emit()
        if self._again:
            self._again = False
            self._open()

    def close(self) -> bool:
        """The window closes. A part that isn't over is lost, as its user was told; one that is, is written."""
        self._again = False
        if self._thread is None:
            return True
        self._stop()
        self._thread.quit()  # the worker's own ``ended`` would arrive on this thread, which waits here
        return bool(self._thread.wait(STOP_TIMEOUT_MS))


class Interface:
    def __init__(self, recorder: Recorder) -> None:
        self.recorder = recorder
        self._engine = QQmlApplicationEngine()
        self._engine.warnings.connect(_log_qml)
        self._translator = cast(Translator, self._engine.singletonInstance("Yeddin", "Translator"))
        recorder.languageChanged.connect(self._speak)
        self._speak()
        self._engine.setInitialProperties({"app": recorder})
        self._engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Main.qml")))
        if not self._engine.rootObjects():
            raise RuntimeError("Main.qml did not load; the log has the reason")
        self.window = cast(QQuickWindow, self._engine.rootObjects()[0])
        area = self.window.screen().availableGeometry()
        self.window.setGeometry(in_sight(self.window.geometry(), self.window.frameGeometry(), area))
        self._title_bar = TitleBar(self.window)
        recorder.partOver.connect(self._call)

    def _speak(self) -> None:
        self._translator.speak(str(self.recorder.language))

    def _call(self) -> None:
        if not self.window.isActive():
            self.window.alert(0)  # until it is looked at

    def close(self) -> bool:
        self.window.hide()
        stopped = self.recorder.close()
        if stopped:
            del self._engine
        return stopped
