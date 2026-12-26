"""The keyboard on the screen: comes when the hand clicks into a text field, and types what the hand pinches.

- After a click, the system is asked what now has the keyboard (``TextFields``), on a thread of its own, since the
  program that is asked may take its time.
- The window (``qml/Keyboard.qml``) takes clicks but never the focus: the text field keeps the keyboard.
- It lies at the bottom of the screen, or at the top when it would cover the place that was clicked.
- It is there only in mouse mode, the one mode in which the hand can press its keys.
- What is typed goes straight to the system (``TextOutput``). It is never kept, nor logged.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QLocale, QObject, QPoint, QRect, Qt, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtQuick import QQuickWindow

from yeddin.application.gesture_control import ControlState
from yeddin.application.keyboard import Kind, Typing, answer_to, languages_for
from yeddin.bootstrap import build_fields, build_text
from yeddin.domain.ports import TextField, TextFields, TextOutput
from yeddin.ui.backend import Backend
from yeddin.ui.overlay import float_window

log = logging.getLogger(__name__)

#: When the system is asked after a click, in seconds. A program needs a moment to move the keyboard; one that has
#: never been asked before, like a browser, needs a longer one.
_ASK_AFTER_S = (0.12, 0.3, 0.6)
_PREPARE_EVERY_S = 1.0
_END_WITHIN_S = 2.0
_MARGIN = 14  # between the keyboard and the edge of the screen
_LETTER, _SHARE = 76, 0.70  # a letter's width: at most this, and the whole keyboard at most this much of the screen

_FLAGS = (
    Qt.WindowType.Tool
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.WindowDoesNotAcceptFocus
    | Qt.WindowType.NoDropShadowWindowHint
)
if sys.platform == "linux":
    _FLAGS |= Qt.WindowType.BypassWindowManagerHint


class Watcher(QObject):
    """Asks what has the keyboard, some time after each click.

    Its thread is Python's, not Qt's: if a program that hangs still keeps it waiting when Yeddin quits, it is simply
    left behind, while Qt would end the whole app with a crash.
    """

    answered = Signal(object)  # True: a text field was clicked; False: something else; None: neither

    def __init__(self, build: Callable[[], TextFields]) -> None:
        super().__init__()
        self._build = build
        self._clicks: queue.SimpleQueue[float | None] = queue.SimpleQueue()
        self._ending = threading.Event()
        self._thread = threading.Thread(target=self._run, name="text fields", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def ask(self) -> None:
        self._clicks.put(time.monotonic())

    def end(self) -> bool:
        """Whether it ended in time."""
        self._ending.set()
        self._clicks.put(None)
        self._thread.join(_END_WITHIN_S)
        return not self._thread.is_alive()

    def _run(self) -> None:
        try:
            fields = self._build()
        except OSError as exc:
            log.info("Text fields can't be noticed, so the keyboard comes from the menu only: %s", exc)
            return
        try:
            while True:
                fields.prepare()
                try:
                    at = self._clicks.get(timeout=_PREPARE_EVERY_S)
                except queue.Empty:
                    continue
                if at is None:
                    break
                self._look(fields, at)
        except Exception:
            log.exception("Text fields can't be noticed any more")
        finally:
            fields.close()

    def _look(self, fields: TextFields, at: float) -> None:
        click = fields.cursor()
        field: TextField | None = None
        for wait in _ASK_AFTER_S:
            self._ending.wait(max(at + wait - time.monotonic(), 0))
            if not self._clicks.empty():
                return  # there is a newer click, or it is over
            if (field := fields.focused()) is not None:
                break
        self.answered.emit(answer_to(field, click))


class KeyboardModel(QObject):
    """The keys, for ``Keyboard.qml``."""

    rowsChanged = Signal()
    shiftChanged = Signal()
    languageChanged = Signal(str)
    closed = Signal()

    def __init__(self, build: Callable[[], TextOutput], language: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        wanted = list(QLocale.system().uiLanguages())
        offered = languages_for(wanted)
        self._build = build
        self._typing = Typing(self, offered, language)
        self._output: TextOutput | None = None

    def type(self, text: str) -> None:
        self._system().type(text)

    def tap(self, key: Any) -> None:
        self._system().tap(key)

    def _system(self) -> TextOutput:
        if self._output is None:
            self._output = self._build()
        return self._output

    def _rows(self) -> list[list[dict[str, Any]]]:
        return [
            [{"kind": k.kind.value, "text": k.text, "width": k.width, "more": list(k.more)} for k in row]
            for row in self._typing.rows()
        ]

    rows = Property(list, _rows, notify=rowsChanged)
    shift = Property(int, lambda self: int(self._typing.shift), notify=shiftChanged)
    language = Property(str, lambda self: self._typing.layout.name, notify=rowsChanged)

    @Slot(str, str)
    def press(self, kind: str, text: str) -> None:
        keys = self._typing
        language, signs, shift = keys.language, keys.signs, keys.shift
        try:
            keys.press(Kind(kind), text)
        except OSError as exc:
            log.warning("The key wasn't typed: %s", exc)
        if keys.shift is not shift:
            self.shiftChanged.emit()
        if (keys.language, keys.signs) != (language, signs):
            self.rowsChanged.emit()
        if keys.language != language:
            self.languageChanged.emit(keys.language)

    @Slot()
    def close(self) -> None:
        self.closed.emit()

    def end(self) -> None:
        if self._output is not None:
            self._output.close()
            self._output = None


def place_for(size: tuple[int, int], area: QRect, clicked: QPoint) -> QPoint:
    """At the bottom of ``area``, or at its top if it would cover the place that was clicked."""
    width, height = size
    x = area.left() + (area.width() - width) // 2
    bottom = area.top() + area.height() - height - _MARGIN
    # A field is higher than the point that was clicked in it, and a list of suggestions opens below.
    covers = clicked.y() > bottom - 2 * _MARGIN
    return QPoint(x, area.top() + _MARGIN if covers else bottom)


class Keyboard(QObject):
    """Decides when the keyboard is there, and where."""

    def __init__(
        self,
        backend: Backend,
        window_for: Callable[[KeyboardModel], QQuickWindow],
        fields: Callable[[], TextFields] = build_fields,
        text: Callable[[], TextOutput] = build_text,
    ) -> None:
        super().__init__(backend)
        self._backend, self._fields = backend, fields
        self._opened = False
        self._watcher: Watcher | None = None
        self.model = KeyboardModel(text, backend.settings.interface.keyboard_language, self)
        self.window = window_for(self.model)
        self.window.setFlags(_FLAGS)
        self.window.visibleChanged.connect(self._on_visible)
        self.model.closed.connect(self.close)
        self.model.languageChanged.connect(backend.keyboard_speaks)
        backend.clicked.connect(self._on_click)
        for signal in (backend.phaseChanged, backend.optionsChanged, backend.practiceChanged, backend.doing.changed):
            signal.connect(self._refresh)
        self._refresh()

    @property
    def shown(self) -> bool:
        return bool(self.window.property("wanted"))

    @Slot()
    def open(self) -> None:
        self._opened = True
        self._place()
        self._refresh()

    @Slot()
    def close(self) -> None:
        self._opened = False
        self._refresh()

    def end(self) -> None:
        self.close()
        self._stop_watching()
        self.model.end()
        self.window.close()

    @Slot()
    def _on_click(self) -> None:
        if self.window.isVisible() and self.window.geometry().contains(QCursor.pos()):
            return
        if self._watcher is not None:
            self._watcher.ask()

    @Slot(object)
    def _on_answer(self, opens: bool | None) -> None:
        if opens is True:
            self.open()
        elif opens is False:
            self.close()

    @Slot()
    def _refresh(self) -> None:
        live = self._backend.live and self._backend.practice is None
        if not live:
            self._opened = False
        if live and self._backend.settings.interface.keyboard:
            self._watch()
        elif self._watcher is not None:
            self._stop_watching()
        mode = self._backend.doing.property("mode")
        self.window.setProperty("wanted", self._opened and mode == ControlState.MOUSE.value)

    def _watch(self) -> None:
        if self._watcher is None:
            self._watcher = Watcher(self._fields)
            self._watcher.answered.connect(self._on_answer)
            self._watcher.start()

    def _stop_watching(self) -> None:
        if (watcher := self._watcher) is None:
            return
        self._watcher = None
        watcher.answered.disconnect(self._on_answer)
        if not watcher.end():
            log.warning("The program that was asked for its text field doesn't answer")

    def _place(self) -> None:
        """Only while it isn't there: a keyboard that jumps from under the hand can't be typed on."""
        if self.window.isVisible():
            return
        clicked = QCursor.pos()
        screen = QGuiApplication.screenAt(clicked) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.window.setScreen(screen)
        self.window.setProperty("letter", min(_LETTER, area.width() * _SHARE / float(self.window.property("letters"))))
        self.window.setPosition(place_for((self.window.width(), self.window.height()), area, clicked))

    @Slot(bool)
    def _on_visible(self, shown: bool) -> None:
        if shown:
            float_window(self.window)
            if sys.platform == "darwin" and QGuiApplication.platformName() == "cocoa":
                from yeddin.infrastructure.mac import leave_the_keyboard

                leave_the_keyboard(int(self.window.winId()))
