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

from PySide6.QtCore import QPoint, QPointF
from PySide6.QtQuick import QQuickItem

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.domain.ports import MouseButton
from yeddin.ui.app import App, Interface, prepare
from yeddin.ui.backend import Phase

logging.basicConfig(level=logging.DEBUG)
faulthandler.dump_traceback_later(60, exit=True)  # where every thread is, if it hangs
prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
interface = Interface(Settings(interface=InterfaceSettings(keyboard_language="en")), lambda _: None)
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


def press(*names):
    for name in names:
        click(place(key(name)))
        if name in ("language", "page"):
            wait(0.3)  # other keys, which have to find their places


def read():
    return json.loads(report.read_text())


def look(step):
    wait(0.3)
    there = read()
    seen[step] = {"shown": window.isVisible(), "text": there["text"], "keyboard": there["keyboard"]}
    print(step, seen[step], "at", window.geometry().getRect(), "active", window.isActive(), flush=True)


def picture(name):
    if folder := os.environ.get("YEDDIN_PICTURES"):
        app.primaryScreen().grabWindow(0).save(str(Path(folder) / f"{name}.png"))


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
        look("typed")
        press("back")
        look("one less")
        e = place(key("e"))
        go(e)
        wait(0.1)
        mouse.press(MouseButton.LEFT)
        wait(0.7)
        picture("relatives")
        go(e - QPoint(0, key("e").property("height")))
        wait(0.2)
        mouse.release(MouseButton.LEFT)
        look("a relative")
        press("left")
        press("language", "language")
        press("ض")
        look("Arabic")
        press("language")
        backend.doing.show(ControlStatus(ControlState.SWIPE))
        wait(0.4)
        look("swipe mode")
        backend.doing.show(ControlStatus(ControlState.MOUSE))
        wait(0.4)
        look("mouse mode")
        click(parts["button"])
        wait(1.2)
        look("button again")
        interface.tray.keyboard.trigger()
        look("from the tray")
        click(window.position() + QPoint(window.width() - 30, 16))
        look("closed")
finally:
    program.kill()
backend._set_phase(Phase.IDLE)
look("camera off")
interface.close()
print(json.dumps(seen))
