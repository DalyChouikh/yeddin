"""The keyboard on the screen: comes when the hand clicks into a text field, and types what the hand pinches.

- After a click, the system is asked what now has the keyboard (``TextFields``), on a thread of its own, since the
  program that is asked may take its time.
- The window (``qml/Keyboard.qml``) takes clicks but never the focus: the text field keeps the keyboard.
- It lies at the bottom of the screen, or at the top when it would cover the place that was clicked.
- For a text field, it is there only in mouse mode, the one mode in which the hand can press its keys. When that ends it
  is gone, and only another click brings it back: nobody expects a keyboard after waking Yeddin up.
- Whoever speaks to it may lower the hand: while the microphone is open, mouse mode stays, and so does the keyboard.
- It goes when the text field it came for has lost the keyboard, whatever took it, like a window that closed.
- Opened from the menu, it stays until it is closed there or with its X, or the camera is turned off. It may have been
  opened with the mouse, and the mouse can press its keys too.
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

from PySide6.QtCore import Property, QObject, QPoint, QRect, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtQuick import QQuickWindow

from yeddin.application.gesture_control import ControlState
from yeddin.application.keyboard import Kind, Typing, answer_to, languages_for
from yeddin.bootstrap import build_fields, build_layers, build_text
from yeddin.domain.ports import NotInLayoutError, TextField, TextFields, TextOutput, WindowLayers
from yeddin.ui.backend import Backend
from yeddin.ui.language import wanted_languages
from yeddin.ui.overlay import float_window
from yeddin.ui.packs import Packs
from yeddin.ui.voice import VoiceKey

log = logging.getLogger(__name__)

#: When the system is asked after a click, in seconds. A program needs a moment to move the keyboard; one that has
#: never been asked before, like a browser, needs a longer one.
_ASK_AFTER_S = (0.12, 0.3, 0.6)
_LOOK_EVERY_S = 1.0
#: The keyboard goes when so many looks in a row found no text field: one alone may be a program that is busy.
_GONE_AFTER = 2
_IN_SIGHT_EVERY_MS = 400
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
    """Asks what has the keyboard, some time after each click, and now and then while the keyboard is on the screen.

    Its thread is Python's, not Qt's: if a program that hangs still keeps it waiting when Yeddin quits, it is simply
    left behind, while Qt would end the whole app with a crash.
    """

    answered = Signal(object)  # True: a text field was clicked; False: something else has the keyboard; None: neither

    def __init__(self, build: Callable[[], TextFields]) -> None:
        super().__init__()
        self._build = build
        self._clicks: queue.SimpleQueue[float | None] = queue.SimpleQueue()
        self._ending, self._following = threading.Event(), threading.Event()
        self._missing = 0  # looks in a row that found no text field
        self._thread = threading.Thread(target=self._run, name="text fields", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def ask(self) -> None:
        self._clicks.put(time.monotonic())

    def follow(self, on: bool) -> None:
        """Whether to tell when the text field has lost the keyboard."""
        if on:
            self._following.set()
        else:
            self._following.clear()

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
                    at = self._clicks.get(timeout=_LOOK_EVERY_S)
                except queue.Empty:
                    self._look_again(fields)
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
            if answer_to(field := fields.focused(), click):
                break  # otherwise the program may not be there yet
        self._missing = 0
        self.answered.emit(answer_to(field, click))

    def _look_again(self, fields: TextFields) -> None:
        lost = self._following.is_set() and fields.focused() is None
        self._missing = self._missing + 1 if lost else 0
        if self._missing >= _GONE_AFTER and self._clicks.empty():
            self._missing = 0
            self.answered.emit(False)


class KeyboardModel(QObject):
    """The keys, for ``Keyboard.qml``."""

    rowsChanged = Signal()
    shiftChanged = Signal()
    languageChanged = Signal(str)
    speaks = Signal(bool)  # somebody speaks to it, or no longer does
    closed = Signal()

    def __init__(
        self,
        build: Callable[[], TextOutput],
        language: str,
        packs: Packs,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        wanted = wanted_languages()
        offered = languages_for(wanted)
        self._build = build
        self._typing = Typing(self, offered, language, voice=frozenset(packs.speech))
        self._voice = VoiceKey(packs, self._typing.language, parent=self)
        self._voice.wrote.connect(self._write)
        self._voice.changed.connect(self._on_voice)
        self._output: TextOutput | None = None

    def type(self, text: str) -> None:
        try:
            self._system().type(text)
        except NotInLayoutError:
            log.warning("The computer's keyboard layout lacks a character")
            self._voice.complain("Your keyboard layout can't type this")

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
    voice = Property(QObject, lambda self: self._voice, constant=True)

    @Slot(str, str)
    def press(self, kind: str, text: str) -> None:
        keys = self._typing
        if kind == Kind.VOICE:
            self._voice.press()
            return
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
            self._voice.change(keys.language)
            self.languageChanged.emit(keys.language)

    @Slot()
    def close(self) -> None:
        self.closed.emit()

    @Slot()
    def _on_voice(self) -> None:
        self.speaks.emit(self._voice.busy)

    def drop_voice(self) -> None:
        self._voice.drop()

    @Slot(str)
    def _write(self, text: str) -> None:
        try:
            self.type(text)
        except OSError as exc:
            log.warning("What was said wasn't typed: %s", exc)

    def end(self) -> None:
        self._voice.end()
        if self._output is not None:
            self._output.close()
            self._output = None


def place_for(size: tuple[int, int], area: QRect, clicked: QPoint) -> QPoint:
    """At the bottom of ``area``, or at its top if it would cover the place that was clicked."""
    width, height = size
    x = area.left() + (area.width() - width) // 2
    bottom = area.top() + area.height() - height - _MARGIN
    # A field is higher than the point that was clicked in it, and a list of suggestions opens below. What lies outside
    # the area, like the search box in the taskbar of Windows, is never covered.
    covers = bottom - 2 * _MARGIN < clicked.y() <= area.bottom()
    return QPoint(x, area.top() + _MARGIN if covers else bottom)


class Keyboard(QObject):
    """Decides when the keyboard is there, and where."""

    shownChanged = Signal(bool)

    def __init__(
        self,
        backend: Backend,
        packs: Packs,
        window_for: Callable[[KeyboardModel], QQuickWindow],
        *,
        fields: Callable[[], TextFields] = build_fields,
        text: Callable[[], TextOutput] = build_text,
        layers: Callable[[int], WindowLayers | None] = build_layers,
    ) -> None:
        super().__init__(backend)
        self._backend, self._fields = backend, fields
        self._build_layers = layers
        self._layers: WindowLayers | None = None
        self._in_sight = QTimer(self, interval=_IN_SIGHT_EVERY_MS)
        self._opened = False  # for a text field
        self._pinned = False  # from the menu
        self._in_mouse_mode = False
        self._watcher: Watcher | None = None
        self.model = KeyboardModel(text, backend.settings.interface.keyboard_language, packs, self)
        self.window = window_for(self.model)
        self.window.setFlags(_FLAGS)
        self.window.visibleChanged.connect(self._on_visible)
        self._in_sight.timeout.connect(self._keep_in_sight)
        self.model.closed.connect(self.close)
        self.model.languageChanged.connect(backend.keyboard_speaks)
        self.model.speaks.connect(backend.speaks)
        backend.clicked.connect(self._on_click)
        for signal in (backend.phaseChanged, backend.optionsChanged, backend.practiceChanged, backend.doing.changed):
            signal.connect(self._refresh)
        self._refresh()

    @property
    def shown(self) -> bool:
        return bool(self.window.property("wanted"))

    @Slot()
    def toggle(self) -> None:
        """The menu's line."""
        if self.shown:
            self.close()
            return
        self._pinned = True
        self._place(None)
        self._refresh()

    def _open(self) -> None:
        """For a text field, as long as that has the keyboard."""
        self._opened = True
        self._follow(True)
        self._place(QCursor.pos())
        self._refresh()

    def _field_lost(self) -> None:
        self._opened = False
        self._follow(False)
        self._refresh()

    @Slot()
    def close(self) -> None:
        self._opened = self._pinned = False
        self._follow(False)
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
            self._open()
        elif opens is False:
            self._field_lost()

    @Slot()
    def _refresh(self) -> None:
        live = self._backend.live and self._backend.practice is None
        mouse = self._backend.doing.property("mode") == ControlState.MOUSE.value
        if not live or (self._in_mouse_mode and not mouse):
            self._opened = False
            self._follow(False)
        self._pinned = self._pinned and live
        self._in_mouse_mode = mouse
        if live and self._backend.settings.interface.keyboard:
            self._watch()
        elif self._watcher is not None:
            self._stop_watching()
        wanted = self._pinned or (self._opened and mouse)
        if not wanted:
            self.model.drop_voice()
        if wanted != self.shown:
            self.window.setProperty("wanted", wanted)
            self.shownChanged.emit(wanted)

    def _follow(self, on: bool) -> None:
        if self._watcher is not None:
            self._watcher.follow(on)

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

    def _place(self, field: QPoint | None) -> None:
        """Only while it isn't there: a keyboard that jumps from under the hand can't be typed on."""
        if self.window.isVisible():
            return
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        clicked = field or area.topLeft()
        self.window.setScreen(screen)
        self.window.setProperty("letter", min(_LETTER, area.width() * _SHARE / float(self.window.property("letters"))))
        self.window.setPosition(place_for((self.window.width(), self.window.height()), area, clicked))

    @Slot(bool)
    def _on_visible(self, shown: bool) -> None:
        if not shown:
            self._in_sight.stop()
            if self._layers is not None:
                self._layers.give_back()
            return
        float_window(self.window)
        if sys.platform == "darwin" and QGuiApplication.platformName() == "cocoa":
            from yeddin.infrastructure.mac import leave_the_keyboard

            leave_the_keyboard(int(self.window.winId()))
        if QGuiApplication.platformName() == "windows":
            self._layers = self._layers or self._build_layers(int(self.window.winId()))
        if self._layers is not None:
            self._keep_in_sight()
            self._in_sight.start()

    @Slot()
    def stay_above(self) -> None:
        """Another window of Yeddin's has come up."""
        if self.window.isVisible():
            float_window(self.window)

    @Slot()
    def _keep_in_sight(self) -> None:
        if self._layers is not None:
            self._layers.keep_in_sight()
