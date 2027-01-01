"""Qt application bootstrap."""

from __future__ import annotations

import faulthandler
import logging
import os
import sys
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from types import TracebackType
from typing import cast, override

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QUrl
from PySide6.QtGui import QFont, QIcon
from PySide6.QtQml import QQmlApplicationEngine, QQmlError
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import QApplication

import yeddin.ui.items  # noqa: F401 - registers the items painted in Python with QML
from yeddin import APP_NAME, __version__
from yeddin.bootstrap import SpeechModel
from yeddin.core.paths import logs_dir, models_dir
from yeddin.core.session import name_on_windows
from yeddin.core.settings import Settings
from yeddin.infrastructure.model_store import remove_former_models
from yeddin.ui.backend import Backend
from yeddin.ui.hotkey import GlobalHotkey
from yeddin.ui.keyboard import Keyboard
from yeddin.ui.lamp import RoomLight
from yeddin.ui.language import LANGUAGES, Translator, say
from yeddin.ui.overlay import Overlay
from yeddin.ui.packs import Packs
from yeddin.ui.presenting import Presenting
from yeddin.ui.single import OnlyOne
from yeddin.ui.spotlight import Spotlight
from yeddin.ui.title_bar import TitleBar
from yeddin.ui.tray import Tray, tray_available
from yeddin.ui.updates import Updates

log = logging.getLogger(__name__)

UI = Path(__file__).parent
ICON = UI / "assets" / "icon.png"
TEXT_FONT, ARABIC_FONT = "Yeddin Text", "Yeddin Arabic"  # the files' names for themselves; see Theme.qml
_MAC_MENU = ("Services", "Hide Yeddin", "Hide Others", "Show All", "Quit Yeddin")  # Qt's own, always in English
LAST_WAY_OUT_S = 10  # closing takes well under a second


def _log_uncaught(exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
    # Qt swallows exceptions raised in slots; make sure they at least reach the log file.
    log.critical("Uncaught exception", exc_info=(exc_type, exc, tb))


def _log_qml(warnings: list[QQmlError]) -> None:
    for warning in warnings:
        log.warning("QML: %s", warning.toString())


def prepare() -> None:
    """Call it before the first window.

    Some items are painted in Python. With a render thread, that thread waits for Python's lock while the main thread,
    holding it, waits for the render thread to finish the frame: the app freezes. So Qt draws from the main thread.
    """
    os.environ["QSG_RENDER_LOOP"] = "basic"
    if sys.platform == "win32":
        # Qt asks the graphics card when to draw next. Once Windows has started the card's driver again, as it does
        # when that hangs, no answer comes any more and no window is ever drawn again (docs/DIFFICULTIES.md,
        # 2026-12-30). Without the question, a timer says when.
        os.environ["QT_D3D_NO_VBLANK_THREAD"] = "1"
    QFont.insertSubstitution(TEXT_FONT, ARABIC_FONT)  # letters that the first one doesn't have
    if sys.platform == "linux" and os.environ.get("DISPLAY"):
        # Wayland lets no window choose its place or stay on top, which the overlay needs; X11 windows still may, also
        # on a Wayland desktop. An explicit QT_QPA_PLATFORM wins.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb;wayland")


_GAP = 8  # between the window and the edge of a small screen


def in_sight(window: QRect, frame: QRect, area: QRect) -> QRect:
    """Where ``window`` goes when it opens: in the middle of ``area``, and smaller if it would reach past it, as on a
    laptop whose 768 lines it shares with the taskbar. ``frame`` is the window with its edges; on Windows, Qt gets them
    wrong by a pixel or two, so a gap stays around it."""
    outer = frame.size().boundedTo(area.size() - QSize(2 * _GAP, 2 * _GAP))
    left = area.x() + (area.width() - outer.width()) // 2
    top = area.y() + (area.height() - outer.height()) // 2
    return QRect(QPoint(left, top) + window.topLeft() - frame.topLeft(), window.size() - (frame.size() - outer))


class Interface:
    """The windows, over a ``Backend``. ``leave`` ends the app."""

    def __init__(
        self,
        settings: Settings,
        save_settings: Callable[[Settings], None],
        leave: Callable[[], None] = lambda: None,
        version: str = __version__,
        speech: Mapping[str, SpeechModel] | None = None,
    ) -> None:
        self.backend = Backend(settings, save_settings, version)
        self.backend.has_tray = tray_available
        self.packs = Packs(speech, self.backend)
        self._engine = QQmlApplicationEngine()
        self._engine.warnings.connect(_log_qml)
        self._language = ""
        self._translator = cast(Translator, self._engine.singletonInstance("Yeddin", "Translator"))
        self.backend.optionsChanged.connect(self._speak)
        self._speak()
        self.window = self._load("Main.qml", app=self.backend, packs=self.packs)
        area = self.window.screen().availableGeometry()
        self.window.setGeometry(in_sight(self.window.geometry(), self.window.frameGeometry(), area))
        self.island = self._load("Island.qml", status=self.backend.doing)
        self.title_bar = TitleBar(self.window)
        self.overlay = Overlay(self.backend, self.island)
        self.presenting = Presenting(self.backend)
        self.spotlight = Spotlight(self.backend, self.presenting, self._load("Spotlight.qml"))
        self.keyboard = Keyboard(self.backend, self.packs, lambda model: self._load("Keyboard.qml", keys=model))
        self.overlay.raised.connect(self.keyboard.stay_above)
        self.lamp = RoomLight(self.backend)
        self.lamp.appeared.connect(self.overlay.come_up)
        self._hotkey = GlobalHotkey(settings.control.hotkey, self.backend)
        self._hotkey.activated.connect(self.backend.toggle_control)
        self._hotkey.register()
        self.tray = Tray(
            self.backend,
            self.packs,
            QIcon(str(ICON)),
            open_window=self.open,
            open_settings=self.open_settings,
            leave=leave,
        )
        self.updates = Updates(self.backend)  # looks by itself only once it is started
        self.updates.found.connect(self.tray.tell_newer)
        self.updates.nothing_newer.connect(self.tray.tell_newest)
        self.updates.failed.connect(self.tray.tell_no_answer)
        self.updates.checking.connect(self.tray.set_checking)
        self.tray.checkAsked.connect(self.updates.check_now)
        self.tray.keyboardAsked.connect(self.keyboard.toggle)
        self.keyboard.shownChanged.connect(self.tray.set_keyboard)
        self.backend.quitAsked.connect(leave)
        self.backend.hideAsked.connect(self._hide)

    def _speak(self) -> None:
        language = str(self.backend.language)
        if language == self._language:
            return
        self._language = language
        log.info("The language is %s", LANGUAGES[language])
        self._translator.speak(language)
        if sys.platform == "darwin":
            from yeddin.infrastructure import mac

            mac.name_menu({line: say(language, line) for line in _MAC_MENU})

    def open(self) -> None:
        """Show the window, wherever it went."""
        self.backend.shown = True
        states = self.window.windowStates() & ~Qt.WindowState.WindowMinimized
        self.window.show()
        self.window.setWindowStates(states)
        self.window.raise_()
        self.window.requestActivate()

    def open_settings(self) -> None:
        self.open()
        self.window.setProperty("sheet", "settings")

    def on_dock_click(self, state: Qt.ApplicationState) -> None:
        if state == Qt.ApplicationState.ApplicationActive and not self.backend.shown:
            self.open()

    def _hide(self) -> None:
        self.backend.shown = False
        self.window.hide()
        if not self.backend.settings.interface.stay_explained:
            self.tray.explain()
            self.backend.explained()

    def _load(self, name: str, **properties: object) -> QQuickWindow:
        before = len(self._engine.rootObjects())
        self._engine.setInitialProperties(properties)
        self._engine.load(QUrl.fromLocalFile(str(UI / "qml" / name)))
        roots = self._engine.rootObjects()
        if len(roots) == before:
            raise RuntimeError(f"{name} did not load; the log has the reason")
        return cast(QQuickWindow, roots[-1])

    def close(self) -> bool:
        """False if the camera didn't stop."""
        self.updates.close()
        self.packs.end()
        self.tray.close()
        self._hotkey.unregister()
        self.window.hide()
        self.presenting.end()
        self.spotlight.close()
        self.lamp.close()
        self.overlay.close()
        self.keyboard.end()
        stopped = self.backend.close()
        if stopped:
            del self._engine  # the windows go before the backend they are bound to
        return stopped


class App(QApplication):
    @override
    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Quit:
            # From the system: Command-Q, logging out, a setup that updates Yeddin. Qt would close the window first
            # and give up when that only hides it.
            self.exit(0)
            event.accept()
            return True
        return super().event(event)


def run_gui(settings: Settings, settings_path: Path, version: str = __version__) -> int:
    sys.excepthook = _log_uncaught
    prepare()
    name_on_windows(ICON)
    app = App(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(str(ICON)))
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)  # the title's letters and buttons lie on our dark window
    app.setQuitOnLastWindowClosed(False)  # the overlay's windows don't keep the app alive, nor end it
    only = OnlyOne()
    if not only.claim():
        log.info("Yeddin runs already; it shows its window")
        return 0
    interface = Interface(settings, lambda s: s.save(settings_path), leave=lambda: app.exit(0), version=version)
    interface.updates.start()
    threading.Thread(target=remove_former_models, args=(models_dir(),), name="former models", daemon=True).start()
    only.called.connect(interface.open)
    if sys.platform == "darwin":
        app.applicationStateChanged.connect(interface.on_dock_click)
    code = app.exec()

    log.info("Yeddin ends")
    # From here on nothing may keep the process, and with it the camera, alive. If something hangs, even while Python
    # itself ends, this writes down where and ends the process.
    stuck = (logs_dir() / "stuck.txt").open("w", encoding="utf-8")
    faulthandler.dump_traceback_later(LAST_WAY_OUT_S, exit=True, file=stuck)
    only.release()
    if not interface.close():
        log.error("The camera doesn't answer; ending without it")
        logging.shutdown()
        os._exit(code)
    return code
