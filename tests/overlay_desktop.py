"""Closes Yeddin's real window while the camera runs and tells what is left on the desktop, for test_overlay.py.

Prints what happened line by line, and as the last line what was seen after each step, as JSON.
"""

import json
import sys
import threading
import time

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.domain.gestures import Pose
from yeddin.ui.app import App, Interface, prepare
from yeddin.ui.backend import Phase

prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
interface = Interface(Settings(interface=InterfaceSettings(stay_explained=True)), lambda _: None)
backend, window, capsule = interface.backend, interface.window, interface.island
backend.has_tray = lambda: True
seen = {}


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def close():
    """Click the window's X. On Windows really: there, Qt closes the window before the click is over. Windows then waits
    in this thread for the button to come up, so the click needs a thread of its own."""
    if sys.platform != "win32":
        window.close()
        return
    from yeddin.domain.ports import MouseButton
    from yeddin.infrastructure.win_input import SendInputPointer

    def click():
        mouse = SendInputPointer()
        mouse.press(MouseButton.LEFT)
        time.sleep(0.1)
        mouse.release(MouseButton.LEFT)

    area = window.geometry()
    QCursor.setPos(area.right() - 20, area.top() + 15)
    wait(0.2)
    threading.Thread(target=click).start()


def seen_part():
    """Of the window, in real pixels. Windows adds an edge of 8 pixels to it that nobody sees."""
    if sys.platform != "win32":
        return window.frameGeometry()
    import ctypes
    from ctypes import wintypes

    bounds = wintypes.RECT()
    handle = ctypes.c_void_p(int(window.winId()))
    ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(handle, 9, ctypes.byref(bounds), ctypes.sizeof(bounds))
    ratio = window.devicePixelRatio()
    return QRect(
        QPoint(round(bounds.left / ratio), round(bounds.top / ratio)),
        QPoint(round(bounds.right / ratio) - 1, round(bounds.bottom / ratio) - 1),
    )


def look(step):
    """What is on the screen where the capsule belongs: its dark middle, and how many colours."""
    area = QRect(capsule.x() + capsule.width() - 80, capsule.y() + capsule.height() - 72, 40, 40)
    picture = capsule.screen().grabWindow(0, area.x(), area.y(), area.width(), area.height()).toImage()
    colors = {picture.pixel(x, y) for x in range(0, picture.width(), 4) for y in range(0, picture.height(), 4)}
    seen[step] = {
        "window": window.isVisible(),
        "keyboard": window.isActive(),
        "capsule": capsule.isVisible(),
        "edges": interface.overlay.edges.shown is not None,
    }  # fmt: skip
    focus = app.focusWindow()
    print(
        step, seen[step], "focus", focus and (focus.title() or type(focus).__name__),
        "wanted", capsule.property("wanted"), "exposed", capsule.isExposed(), "opacity", capsule.opacity(),
        "at", capsule.geometry().getRect(), "colours", len(colors), f"{picture.pixel(20, 20):08x}", flush=True,
    )  # fmt: skip


def show(*status, **more):
    backend.doing.show(ControlStatus(*status, **more))


window.activeChanged.connect(lambda: print("  active", window.isActive(), flush=True))
app.focusWindowChanged.connect(lambda w: print("  focus", w and type(w).__name__, w is window, flush=True))
capsule.visibleChanged.connect(lambda shown: print("  capsule", shown, flush=True))
wait(1)
interface.open()
wait(0.8)
look("open")
seen["place"] = [r.getRect() for r in (seen_part(), window.screen().availableGeometry(), window.geometry())]
backend._set_phase(Phase.LIVE)
show(ControlState.MOUSE)
wait(0.8)
show(ControlState.SLEEPING)
wait(0.8)
look("asleep")
close()
wait(1.5)
look("closed")
show(ControlState.SLEEPING, Pose.OPEN_PALM, 0.5, ControlState.MOUSE)
wait(0.5)
show(ControlState.MOUSE)
wait(1)
look("awake")
interface.open()
wait(1)
look("opened again")
close()
wait(1)
look("closed again")
show(ControlState.DISABLED)
wait(1)
look("control off")
show(ControlState.MOUSE)
wait(1)
look("control on")
backend._set_phase(Phase.IDLE)
backend.doing.clear()
wait(1)
look("camera off")
backend._set_phase(Phase.LIVE)
show(ControlState.MOUSE)
wait(1)
look("camera on")
backend._set_phase(Phase.IDLE)
seen["title bar"] = window.property("titleHeight")
interface.close()
print(json.dumps(seen))
