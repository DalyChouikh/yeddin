"""Throwaway: what a restarted graphics driver does to each window, and what brings it back."""

import subprocess
import sys
import time

from PySide6.QtCore import QtMsgType, qInstallMessageHandler

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.ui.app import App, Interface, prepare
from yeddin.ui.backend import Phase

qInstallMessageHandler(lambda kind, _, text: print("  QT", QtMsgType(kind).name, text, flush=True))
prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
interface = Interface(Settings(interface=InterfaceSettings(stay_explained=True)), lambda _: None)
backend, capsule, window = interface.backend, interface.island, interface.window
frames = {"capsule": 0, "window": 0}
for name, w in (("capsule", capsule), ("window", window)):
    w.frameSwapped.connect(lambda n=name: frames.update({n: frames[n] + 1}))
    w.sceneGraphInvalidated.connect(lambda n=name: print("  invalidated", n, flush=True))
    w.sceneGraphInitialized.connect(lambda n=name: print("  initialized", n, flush=True))
    w.sceneGraphError.connect(lambda e, m, n=name: print("  ERROR", n, e, m, flush=True))
shell = ("powershell", "-NoProfile", "-Command")


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def colours(w, box):
    g = w.geometry()
    p = app.primaryScreen().grabWindow(0, g.x() + box[0], g.y() + box[1], box[2], box[3]).toImage()
    every = {p.pixelColor(x, y).name() for x in range(0, p.width(), 3) for y in range(0, p.height(), 3)}
    return len(every), p.pixelColor(p.width() // 2, p.height() // 2).name()


def look(step):
    c = capsule.width() - 200, capsule.height() - 76, 190, 66
    print(
        f"{step:45}", "capsule", colours(capsule, c), "seen", frames["capsule"], capsule.isVisible(),
        "| window", colours(window, (40, 40, 300, 300)), frames["window"], window.isVisible(), flush=True,
    )  # fmt: skip
    frames.update(capsule=0, window=0)


def camera(on):
    backend._set_phase(Phase.LIVE if on else Phase.IDLE)
    if on:
        backend.doing.show(ControlStatus(ControlState.MOUSE))
    else:
        backend.doing.clear()
    wait(1.5)


def restart():
    found = subprocess.run(
        [*shell, "(Get-PnpDevice -Class Display -Status OK).InstanceId"], capture_output=True, text=True, check=False
    ).stdout  # noqa: E501, S603
    for device in filter(None, map(str.strip, found.split("\n"))):
        done = subprocess.run(["pnputil", "/restart-device", device], capture_output=True, text=True, check=False)  # noqa: S603, S607
        print("  driver restarted:", done.returncode, flush=True)
    wait(5)


window.hide()
wait(1)
look("nothing")
camera(True)
wait(4)
look("camera on")
restart()
look("driver restarted")
backend.doing.show(ControlStatus(ControlState.SLEEPING))
wait(2)
look("the mode changes")
backend.doing.show(ControlStatus(ControlState.MOUSE))
wait(6)
look("the mode changes back")
camera(False)
camera(True)
look("camera again")
capsule.update()
wait(1)
look("asked to draw")
camera(False)
camera(True)
look("camera again, second time")
restart()
camera(False)
camera(True)
look("driver, then camera again")
capsule.update()
wait(1)
look("asked to draw")
backend.doing.show(ControlStatus(ControlState.SLEEPING))
wait(2)
look("the mode changes")
capsule.hide()
capsule.show()
wait(1)
look("hidden and shown")
restart()
window.show()
wait(2)
look("driver, then the window opens")
window.update()
wait(1)
look("asked to draw")
restart()
look("driver, with the window open")
window.hide()
wait(1)
window.show()
wait(2)
look("the window again")
interface.close()
