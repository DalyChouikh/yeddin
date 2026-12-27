"""Types into another program with Yeddin's keyboard, its keys clicked with the real mouse, for test_keyboard.py.

Prints what happened line by line, and as the last line what was seen after each step, as JSON.
"""

import faulthandler
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QPointF
from PySide6.QtQuick import QQuickItem

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.voice_typing import VoiceTyping
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.domain.ports import MouseButton
from yeddin.ui.app import App, Interface, prepare
from yeddin.ui.backend import Phase


class Speech:
    """Everything of voice typing but the parts that need a voice: a microphone, and what tells and reads speech."""

    megabytes, piece = 671, 512
    there = follows = False

    def is_there(self):
        return self.there

    def download(self, progress):
        self.there = True

    def load(self):
        return self

    def start(self, heard):
        heard(np.full(16_000, 0.1, np.float32))

    def stop(self): ...

    def reset(self): ...

    def close(self): ...

    def read(self, sound, language=""):
        return " Euh, l'été sera beau." if language else float(sound.any())


logging.basicConfig(level=logging.DEBUG)
faulthandler.dump_traceback_later(100, exit=True)  # where every thread is, if it hangs
prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
speech = Speech()
settings = Settings(interface=InterfaceSettings(keyboard_language="en"))
interface = Interface(settings, lambda _: None, speech=dict.fromkeys(("en", "fr", "ar"), speech))
backend, keyboard = interface.backend, interface.keyboard
window = keyboard.window
interface.window.hide()  # a click on it would drag it, and wait for a button that nobody lets go
seen = {}


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def pointer():
    """The real mouse, as Yeddin moves it."""
    if sys.platform == "win32":
        from yeddin.infrastructure.win_input import SendInputPointer

        return SendInputPointer()
    if sys.platform == "darwin":
        from yeddin.infrastructure.mac import QuartzPointer

        return QuartzPointer()
    from yeddin.infrastructure.x11 import XTestPointer

    return XTestPointer()


mouse = pointer()


def go(at):
    size = app.primaryScreen().size()
    mouse.move_to(at.x() / (size.width() - 1), at.y() / (size.height() - 1))


def click(at, hold=0.08):
    """As the hand does it."""
    go(at)
    wait(0.15)
    mouse.press(MouseButton.LEFT)
    wait(hold)
    mouse.release(MouseButton.LEFT)
    wait(0.05)
    backend.clicked.emit()


def keys(item=None):
    item = item or window.contentItem()
    for child in item.childItems():
        if child.objectName() == "key":
            yield child
        yield from keys(child)


def place(item, dx=0.0, dy=0.0) -> QPoint:
    middle = item.mapToScene(QPointF(item.width() / 2 + dx, item.height() / 2 + dy))
    return window.position() + middle.toPoint()


def key(name) -> QQuickItem:
    return next(k for k in keys() if name in (k.property("text"), k.property("kind")))


def answer(text, item=None) -> QQuickItem | None:
    """A button of the question that comes before the download."""
    item = item or window.contentItem()
    if item.property("text") == text and item.property("bright") is not None:
        return item
    return next((found for child in item.childItems() if (found := answer(text, child))), None)


def press(*names):
    for name in names:
        click(place(key(name)))
        if name in ("language", "page"):
            wait(0.3)  # other keys, which have to find their places


def read():
    late = time.monotonic() + 2
    while True:
        try:
            return json.loads(report.read_text())
        except PermissionError:  # Windows, while the other program puts a new one in its place
            if time.monotonic() > late:
                raise
            time.sleep(0.01)


def menu_line(*, by_hand):
    """The line of the menu beside the clock. The hand's click also asks what has the keyboard now, and a menu isn't a
    text field; the mouse may be used while no hand is there."""
    line, menu = interface.tray.keyboard, interface.tray.menu
    if sys.platform == "darwin":  # its menus aren't Qt's
        line.trigger()
    else:
        go(QPoint(5, 5))
        wait(0.2)
        menu.popup(app.primaryScreen().availableGeometry().topLeft() + QPoint(200, 60))  # clear of the keyboard
        wait(0.5)
        at = menu.mapToGlobal(menu.actionGeometry(line).center())
        for left in range(40, -1, -4):  # Qt's menus don't notice a pointer that jumps
            go(at - QPoint(left, 0))
            wait(0.03)
        mouse.press(MouseButton.LEFT)
        wait(0.08)
        mouse.release(MouseButton.LEFT)
        wait(0.05)
    if by_hand:
        backend.clicked.emit()


def speak():
    """The microphone key: no at first, then the download, then a sentence."""
    voice = keyboard.model._voice
    voice._build = lambda loads, **tells: VoiceTyping(speech, speech, {k: m.load for k, m in loads.items()}, **tells)
    press("voice")
    wait(0.4)
    picture("voice question")
    asked = voice.state
    click(place(answer("Not now")))
    press("voice")
    wait(0.4)
    click(place(answer("Download")))
    wait(0.5)
    press("voice")
    wait(0.5)
    picture("voice")
    listening = voice.state
    press("voice")
    wait(0.5)
    look("spoken", "Hi ضL'été sera beau.é")
    seen["spoken"] |= {"states": [asked, listening, voice.state]}


def look(step, text=None):
    """``text`` is what the field should hold by now. On a busy computer, the other program can take a moment."""
    wait(0.3)
    late = time.monotonic() + 3
    while text is not None and read()["text"] != text and time.monotonic() < late:
        wait(0.1)
    there = read()
    seen[step] = {"shown": window.isVisible(), "text": there["text"], "keyboard": there["keyboard"]}
    print(step, seen[step], "at", window.geometry().getRect(), "active", window.isActive(), flush=True)


def picture(name):
    if folder := os.environ.get("YEDDIN_PICTURES"):
        app.primaryScreen().grabWindow(0).save(str(Path(folder) / f"{name}.png"))


def search():
    """Into Windows' own search, whose window lies in a layer above every program's."""
    import ctypes
    from ctypes import byref, c_int, c_void_p, wintypes

    from yeddin.infrastructure.win_com import Variant, call
    from yeddin.infrastructure.win_fields import _GET_FOCUSED_ELEMENT, _GET_PROPERTY, AutomationFields

    user32, windows, s_key, up = ctypes.WinDLL("user32"), 0x5B, 0x53, 2
    user32.GetForegroundWindow.restype = c_void_p
    user32.GetWindowRect.argtypes = (c_void_p, c_void_p)
    fields = AutomationFields()

    def strike(*those):
        for k in those:
            user32.keybd_event(k, 0, 0, 0)
        for k in reversed(those):
            user32.keybd_event(k, 0, up, 0)

    def bottom():
        r = wintypes.RECT()
        user32.GetWindowRect(user32.GetForegroundWindow(), byref(r))
        return r.bottom

    def value():
        element, answer = c_void_p(), Variant()
        call(fields._automation, _GET_FOCUSED_ELEMENT, (c_void_p,), byref(element))
        call(element, _GET_PROPERTY, (c_int, c_void_p), 30045, byref(answer))  # UIA_ValueValuePropertyId
        return ctypes.c_wchar_p.from_buffer(answer, 8).value

    strike(windows, s_key)
    wait(6)  # the first time, it takes its time
    box = fields.focused()
    print("the search box:", box, "its window's bottom:", bottom(), flush=True)
    if not box:
        return None
    before = bottom()
    click(QPoint((box.left + box.right) // 2, (box.top + box.bottom) // 2))
    wait(2.5)
    picture("search")
    there = {"shown": window.isVisible(), "lower": bottom() < before}
    if window.isVisible():
        press("h", "i")
        wait(1)
        picture("search-typed")
        there |= {"text": value(), "still shown": window.isVisible()}
    strike(0x1B)
    wait(0.5)
    strike(0x1B)
    wait(4.5)
    return there | {"after it": window.isVisible()}


report = Path(tempfile.mkdtemp()) / "report"
backend._set_phase(Phase.LIVE)
backend.doing.show(ControlStatus(ControlState.MOUSE))
program = subprocess.Popen([sys.executable, str(Path(__file__).with_name("text_program.py")), str(report)])  # noqa: S603
try:
    wait(4)
    parts = {name: QPoint(*read()[name]) for name in ("field", "fixed", "button")}
    click(parts["button"])
    wait(1)
    look("button")
    click(parts["fixed"])
    wait(1)
    look("read only")
    click(parts["field"])
    wait(1.2)
    look("field")
    seen["clear of the field"] = not window.geometry().contains(parts["field"])
    if window.isVisible():
        go(place(key("h")))
        wait(0.3)
        picture("keyboard")
        press("shift", "h", "i", "space", "1")
        look("typed", "Hi 1")
        press("back")
        look("one less", "Hi ")
        e = place(key("e"))
        go(e)
        wait(0.1)
        mouse.press(MouseButton.LEFT)
        wait(0.7)
        picture("relatives")
        go(e - QPoint(0, key("e").property("height")))
        wait(0.2)
        mouse.release(MouseButton.LEFT)
        look("a relative", "Hi é")
        press("left")
        press("language", "language")
        press("ض")
        look("Arabic", "Hi ضé")
        press("language", "language")
        speak()
        press("language", "language")
        backend.doing.show(ControlStatus(ControlState.SWIPE))
        wait(0.4)
        look("swipe mode")
        backend.doing.show(ControlStatus(ControlState.MOUSE))
        wait(0.4)
        look("mouse mode")
        click(parts["field"])
        wait(1.2)
        look("field again")
        click(parts["button"])
        wait(1.2)
        look("button again")
        keyboard.close()  # or the line would hide it
        wait(0.4)
        menu_line(by_hand=True)
        wait(2.5)
        look("from the menu")
        backend.doing.show(ControlStatus(ControlState.SLEEPING))
        wait(0.4)
        look("no hand")
        menu_line(by_hand=False)
        wait(0.4)
        look("hidden from the menu")
        menu_line(by_hand=False)
        wait(0.4)
        look("by mouse")
        click(window.position() + QPoint(window.width() - 30, 16))
        look("closed")
        backend.doing.show(ControlStatus(ControlState.MOUSE))
        click(parts["field"])
        wait(1.2)
        press("enter")
        wait(4)
        look("the field has lost it")
        menu_line(by_hand=True)
        wait(4)
        look("from the menu, without a field")
        keyboard.close()
        if sys.platform == "win32":
            seen["search"] = search()
            print("search", seen["search"], flush=True)
finally:
    program.kill()
backend._set_phase(Phase.IDLE)
look("camera off")
interface.close()
print(json.dumps(seen))
