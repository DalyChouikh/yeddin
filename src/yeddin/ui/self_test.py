"""``yeddin --self-test FOLDER``: starts everything but the camera and the mouse, and writes pictures of the windows.

It is how the build checks the packaged app, where a missing file only shows when something first needs it.
"""

from __future__ import annotations

import faulthandler
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import override

import numpy as np
from PySide6.QtCore import QEventLoop, QObject, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QFontMetricsF
from PySide6.QtNetwork import QSslSocket
from PySide6.QtWidgets import QApplication

from yeddin.application.engine import FrameResult
from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.session import SessionFrame
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.domain.gestures import Pose
from yeddin.domain.hand import TrackingResult
from yeddin.domain.ports import RATE
from yeddin.ui.app import ARABIC_FONT, TEXT_FONT, Interface, prepare
from yeddin.ui.backend import Phase
from yeddin.ui.language import language_for, wanted_languages
from yeddin.ui.worker import FramePacket, to_qimage

log = logging.getLogger(__name__)

_SAMPLES = {TEXT_FONT: "Open your hand to begin", ARABIC_FONT: "افتح يدك لتبدأ"}
SIZE = (960, 640)  # so that the pictures can be compared between computers
PATIENCE_S = 60  # the whole test takes about 10 s


class _Problems(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.found: list[str] = []

    @override
    def emit(self, record: logging.LogRecord) -> None:
        self.found.append(record.getMessage())

    def report(self, folder: Path) -> int:
        """What the self-test answers with: 0 if there were none."""
        logging.getLogger().removeHandler(self)  # or reporting a problem would count as another one
        for message in self.found:
            log.error("self-test: %s", message)
        (folder / "result.txt").write_text("\n".join(self.found) or "ok\n", encoding="utf-8")
        return 1 if self.found else 0


def _wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _wait_until_open(panel: QObject | None) -> None:
    """A busy computer draws few pictures a second, and the panel then takes longer to come to rest."""
    for _ in range(50):
        if panel is None or panel.property("grown") == 1:
            return
        _wait(200)


def _track(settings: Settings) -> FramePacket:
    """A frame through the whole chain: the hand model, the trained models, the controller (which finds no hand)."""
    from yeddin.bootstrap import build_controller, build_front, build_tracker
    from yeddin.infrastructure.bundled_models import load_face_finder
    from yeddin.infrastructure.no_output import NullKeys, NullPointer

    yy, xx = np.mgrid[0:720, 0:1280]
    image = np.stack([40 + xx // 12, 60 + yy // 8, 90 + (xx + yy) // 20], axis=-1).astype(np.uint8)
    tracker = build_tracker(settings)
    try:
        hands = tracker.detect(image, 1, settings.control.dominant_hand)
    finally:
        tracker.close()
    finder = load_face_finder()
    for closely in (False, True):
        finder.find(image, closely=closely)
    front = build_front()
    front.look()
    front.close()
    controller = build_controller(settings, NullPointer(), NullKeys())
    controller.update(TrackingResult(1, hands, 0.0))
    controller.close()
    shown = ControlStatus(ControlState.MOUSE, Pose.POINT, action="Volume up", anchor=(0.45, 0.5))
    return FramePacket(
        to_qimage(image), SessionFrame(FrameResult(image, TrackingResult(1, hands, 0.0), 0.0, 0.0), shown)
    )


def _check_fonts() -> None:
    """The interface's own fonts have to be there, in weights that differ."""
    for family, sample in _SAMPLES.items():
        widths = []
        for weight in (QFont.Weight.Normal, QFont.Weight.Medium, QFont.Weight.DemiBold, QFont.Weight.Bold):
            font = QFont(family)
            font.setPixelSize(200)  # Windows counts in whole pixels, a letter at a time
            font.setWeight(weight)
            widths.append(QFontMetricsF(font).horizontalAdvance(sample))
        if family not in QFontDatabase.families() or widths != sorted(set(widths)):
            log.warning("the font %s isn't right: widths %s", family, widths)


def _check_secure_connections() -> None:
    """Without them there would never be news of a newer version, and nobody would notice."""
    if not QSslSocket.supportsSsl():
        log.warning("no secure connections: Qt has only %s", QSslSocket.availableBackends())


def _check_voice_typing(step: Callable[[str], None]) -> None:
    """Its libraries, and its detector on silence. The speech models aren't part of the app, but if one is there, it
    reads the silence too."""
    import miniaudio

    from yeddin.bootstrap import build_speech
    from yeddin.infrastructure import tinyasr
    from yeddin.infrastructure.bundled_models import load_speech_detector

    tinyasr.library()
    for language, model in build_speech().items():
        if model.is_there():
            transcriber = model.load()
            text = transcriber.read(np.zeros(RATE, np.float32))
            transcriber.close()
            step(f"silence read in {language}")
            if text:
                log.warning("the speech model for %s reads silence as %r", language, text)
    detector = load_speech_detector()
    sure = max(detector.read(np.zeros(detector.piece, np.float32)) for _ in range(30))
    if sure > 0.3 or not miniaudio.get_enabled_backends():
        log.warning("voice typing isn't right: %.2f sure that silence is speech", sure)


def _picture_settings(interface: Interface, picture: Callable[[str], None]) -> None:
    """In every language, English last. A text that isn't there in one is a problem in the log."""
    interface.backend.optionsChanged.emit()
    interface.window.setProperty("sheet", "settings")
    _wait(2000)
    _wait_until_open(interface.window.findChild(QObject, "settings"))
    picture("settings")
    for language in ("ar", "fr", "en"):
        interface.backend.setOption("language", language)
        _wait(700)
        if language != "en":
            picture(f"settings-{language}")
    interface.window.setProperty("sheet", "")


def _picture_keyboard(interface: Interface, folder: Path) -> None:
    keyboard = interface.keyboard.window
    keyboard.setProperty("wanted", True)
    _wait(700)
    keyboard.grabWindow().save(str(folder / "keyboard.png"))
    keyboard.setProperty("wanted", False)


def run_self_test(folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    stuck = (folder / "stuck.txt").open("w", encoding="utf-8")
    faulthandler.dump_traceback_later(PATIENCE_S, exit=True, file=stuck)  # where every thread is, if it hangs

    def step(name: str) -> None:
        with (folder / "steps.txt").open("a", encoding="utf-8") as steps:
            steps.write(f"{name}\n")

    step("begin")
    problems = _Problems()
    logging.getLogger().addHandler(problems)
    prepare()
    app = QApplication(sys.argv[:1])
    settings = Settings(interface=InterfaceSettings(language="en"))  # as the pictures to compare with
    packet = _track(settings)
    step("tracked")
    step(f"the system's language: {language_for('', wanted_languages())}")
    interface = Interface(settings, lambda _: None)
    interface.backend.has_tray = lambda: True  # so that the pictures show the same settings everywhere
    window, screen = interface.window, app.primaryScreen()
    window.resize(*SIZE)

    def picture(name: str) -> None:
        window.grabWindow().save(str(folder / f"{name}.png"))
        step(name)

    _wait(1500)
    _check_fonts()
    _check_secure_connections()
    _check_voice_typing(step)
    picture("start")
    _picture_settings(interface, picture)
    interface.backend._set_phase(Phase.STARTING)
    interface.backend.show(packet)
    _wait(1500)
    picture("live")
    _picture_keyboard(interface, folder)
    interface.backend._begin_practice()
    interface.backend.show(packet)
    _wait(1500)
    picture("practice")
    interface.backend.endPractice()
    window.showMinimized()
    _wait(1200)
    screen.grabWindow(0).save(str(folder / "desktop.png"))
    step("desktop")
    interface.close()
    step("closed")
    faulthandler.cancel_dump_traceback_later()
    stuck.close()
    return problems.report(folder)
