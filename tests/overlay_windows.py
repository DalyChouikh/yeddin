"""What other programs and Windows itself can do to the capsule on the desktop, for test_overlay.py.

Prints line by line what happened, and as the last line, as JSON, whether the capsule was seen after each step.
"""

import ctypes
import json
import subprocess
import sys
import time
from collections import Counter
from ctypes import wintypes

from PySide6.QtCore import QRect

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.ui.app import App, Interface, prepare
from yeddin.ui.backend import Phase

prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
interface = Interface(Settings(interface=InterfaceSettings(stay_explained=True)), lambda _: None)
backend, capsule = interface.backend, interface.island
user32 = ctypes.WinDLL("user32")
user32.SetWindowPos.argtypes = (ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_uint)
user32.GetWindow.argtypes, user32.GetWindow.restype = (ctypes.c_void_p, ctypes.c_uint), ctypes.c_void_p
user32.IsWindowVisible.argtypes = (ctypes.c_void_p,)
user32.GetClassNameW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int)
user32.GetWindowRect.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
seen = {}
SHELL = ("powershell", "-NoProfile", "-Command")
print("on", app.platformName(), "drawn by", capsule.rendererInterface().graphicsApi().name, flush=True)
app.screenAdded.connect(lambda x: print("  a screen came", x.name(), x.geometry().getRect(), flush=True))
app.screenRemoved.connect(lambda x: print("  a screen went", x.name(), flush=True))
app.primaryScreenChanged.connect(lambda x: print("  main screen now", x.name() if x else None, flush=True))
capsule.sceneGraphInvalidated.connect(lambda: print("  the graphics card's things are gone", flush=True))
capsule.visibleChanged.connect(lambda x: print("  capsule visible", x, flush=True))
COVER = """
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QRasterWindow, QPainter
class W(QRasterWindow):
    def paintEvent(self, _): QPainter(self).fillRect(0, 0, 4000, 4000, QColor("#ffffff"))
app = QGuiApplication(sys.argv); w = W()
w.setFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
a = app.primaryScreen().availableGeometry(); w.setGeometry(a.right() - 500, a.bottom() - 300, 501, 301); w.show()
app.exec()
"""


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def above():
    """The windows over the capsule, the uppermost last."""
    found, window = [], user32.GetWindow(int(capsule.winId()), 3)  # GW_HWNDPREV
    while window and len(found) < 60:
        if user32.IsWindowVisible(window):
            name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(window, name, 64)
            r = wintypes.RECT()
            user32.GetWindowRect(window, ctypes.byref(r))
            found.append(f"{name.value} {r.left},{r.top},{r.right},{r.bottom}")
        window = user32.GetWindow(window, 3)
    return found


def look(step):
    """Is the capsule's dark face on the screen, in the corner where it belongs?"""
    screen = app.primaryScreen()
    corner = screen.availableGeometry()
    area = QRect(corner.right() - 79, corner.bottom() - 71, 40, 40)
    picture = screen.grabWindow(0, area.x(), area.y(), area.width(), area.height()).toImage()
    points = [picture.pixelColor(x, y) for x in range(0, picture.width(), 4) for y in range(0, picture.height(), 4)]
    beside = screen.grabWindow(0, corner.right() - 480, corner.bottom() - 20, 4, 4).toImage().pixelColor(1, 1).name()
    dark = sum(18 <= c.red() <= 60 and c.red() <= c.green() <= c.blue() <= c.red() + 16 for c in points)
    seen[step] = dark * 4 > len(points)
    print(
        step, "SEEN" if seen[step] else "NOT SEEN", f"dark {dark} of {len(points)}", points[0].name(),
        "visible", capsule.isVisible(),
        "at", capsule.geometry().getRect(), "screen", screen.geometry().getRect(), corner.getRect(),
        "edges", interface.overlay.edges.shown is not None, "beside it", beside, "above it", above(), flush=True,
    )  # fmt: skip


def camera(on):
    backend._set_phase(Phase.LIVE if on else Phase.IDLE)
    if on:
        backend.doing.show(ControlStatus(ControlState.MOUSE))
    else:
        backend.doing.clear()
    wait(1)


def mode(state):
    backend.doing.show(ControlStatus(state))
    wait(1.5)


def run(*command):
    done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    print("  $", *command, "->", done.returncode, done.stderr.strip()[-300:], flush=True)
    return done.stdout


drawn = Counter()
capsule.frameSwapped.connect(lambda: drawn.update(["capsule"]))
interface.window.frameSwapped.connect(lambda: drawn.update(["window"]))
wait(1)
camera(True)
wait(5)  # the list of gestures closes
look("camera on")

cover = subprocess.Popen([sys.executable, "-c", COVER])  # noqa: S603
wait(4)
look("another window that stays on top")
assert not seen.pop("another window that stays on top")  # or nothing is shown by what follows
mode(ControlState.SWIPE)
look("covered, and the mode changes")
cover.kill()
cover = subprocess.Popen([sys.executable, "-c", COVER])  # noqa: S603
wait(4)
camera(False)
camera(True)
look("covered, and the camera starts again")
cover.kill()


def show_desktop(when):
    run(*SHELL, "(New-Object -ComObject Shell.Application).ToggleDesktop()")
    wait(2)
    look(f"the desktop is shown, {when}")
    run(*SHELL, "(New-Object -ComObject Shell.Application).ToggleDesktop()")
    wait(2)
    look(f"the windows are back, {when}")


show_desktop("at first")
user32.SetWindowPos(int(capsule.winId()), 1, 0, 0, 0, 0, 0x13)  # HWND_BOTTOM: also takes "always on top" away
wait(1)
mode(ControlState.SWIPE)
look("put behind everything, and the mode changes")
show_desktop("after that")

for device in run(*SHELL, "(Get-PnpDevice -Class Display -Status OK).InstanceId").split():
    run("pnputil", "/restart-device", device)
wait(5)
drawn.clear()
mode(ControlState.SLEEPING)
look("the graphics driver starts again, and the mode changes")
seen["it is drawn after that"] = drawn["capsule"] > 5
camera(False)
camera(True)
look("and the camera starts again")
interface.open()
wait(2)
drawn.clear()
interface.window.setProperty("sheet", "settings")
wait(1)
seen["the window is drawn too"] = drawn["window"] > 5
print("  drawn since", dict(drawn), flush=True)
interface.close()
print(json.dumps(seen))
