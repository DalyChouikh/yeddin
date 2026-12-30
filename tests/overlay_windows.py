"""What other programs and Windows itself can do to the capsule on the desktop, for test_overlay.py.

Prints line by line what happened, and as the last line, as JSON, whether the capsule was seen after each step.
"""

import ctypes
import json
import subprocess
import sys
import time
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
user32.PostMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p)
seen = {}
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
        "visible", capsule.isVisible(), "wanted", capsule.property("wanted"), "exposed", capsule.isExposed(),
        "at", capsule.geometry().getRect(), "screen", screen.geometry().getRect(), corner.getRect(),
        "edges", interface.overlay.edges.shown is not None, "beside it", beside, "above it", above(), flush=True,
    )  # fmt: skip


class Mode(ctypes.Structure):
    _fields_ = (
        ("name", wintypes.WCHAR * 32), ("spec", wintypes.WORD), ("driver", wintypes.WORD), ("size", wintypes.WORD),
        ("extra", wintypes.WORD), ("fields", wintypes.DWORD), ("union", ctypes.c_byte * 16),
        ("color", ctypes.c_short), ("duplex", ctypes.c_short), ("y", ctypes.c_short), ("tt", ctypes.c_short),
        ("collate", ctypes.c_short), ("form", wintypes.WCHAR * 32), ("pixels", wintypes.WORD), ("bits", wintypes.DWORD),
        ("width", wintypes.DWORD), ("height", wintypes.DWORD), ("flags", wintypes.DWORD), ("hz", wintypes.DWORD),
        ("rest", wintypes.DWORD * 8),
    )  # fmt: skip


def resolution(width, height):
    mode = Mode(size=ctypes.sizeof(Mode), fields=0x80000 | 0x100000, width=width, height=height)
    print("  resolution", width, height, "answer", user32.ChangeDisplaySettingsW(ctypes.byref(mode), 0), flush=True)


def camera(on):
    backend._set_phase(Phase.LIVE if on else Phase.IDLE)
    if on:
        backend.doing.show(ControlStatus(ControlState.MOUSE))
    else:
        backend.doing.clear()
    wait(1)


wait(1)
camera(True)
wait(5)  # the list of gestures closes
look("camera on")

cover = subprocess.Popen([sys.executable, "-c", COVER])  # noqa: S603
wait(4)
look("another window that stays on top")
backend.doing.show(ControlStatus(ControlState.SLEEPING))
wait(2)
look("covered, and the mode changes")
backend.doing.show(ControlStatus(ControlState.MOUSE))
camera(False)
camera(True)
wait(1)
look("covered, and the camera starts again")
cover.kill()
wait(1)
look("the other window has gone")

was = app.primaryScreen().geometry()
resolution(800, 600)
wait(3)
look("another resolution")
resolution(was.width(), was.height())
wait(3)
look("the resolution as before")

handle = int(capsule.winId())
user32.SetWindowPos(handle, 1, 0, 0, 0, 0, 0x13)  # HWND_BOTTOM: also takes "always on top" away
wait(2)
look("put behind everything")
user32.SetWindowPos(handle, -1, 0, 0, 0, 0, 0x13)
wait(1)

subprocess.run(["taskkill", "/f", "/im", "explorer.exe"], check=False, capture_output=True)  # noqa: S607
wait(3)
look("the taskbar is gone")
subprocess.Popen(["explorer.exe"])  # noqa: S607
wait(6)
look("the taskbar is back")


def run(*command):
    done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    print("  $", *command, "->", done.returncode, (done.stdout + done.stderr).strip()[-600:], flush=True)
    return done.stdout


interface.window.show()
wait(1)
at = interface.window.geometry().center()
click = f"""
import ctypes, time
u = ctypes.windll.user32
for _ in range(12):
    time.sleep(1); u.SetCursorPos({at.x()}, {at.y()}); u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0)
"""
clicks = subprocess.Popen([sys.executable, "-c", click])  # noqa: S603
time.sleep(14)  # as if the computer were too busy: Windows puts a picture in the place of a window that doesn't answer
wait(3)
look("Yeddin didn't answer for 14 seconds")
clicks.wait()
interface.window.hide()
wait(1)
look("its window closed")

shell = ("powershell", "-NoProfile", "-Command")
found = run(*shell, "(Get-PnpDevice -Class Display -Status OK).InstanceId").split("\n")
for device in filter(None, map(str.strip, found)):
    run("pnputil", "/restart-device", device)
wait(6)
look("the graphics driver starts again")
for device in filter(None, map(str.strip, found)):
    run(*shell, f"Disable-PnpDevice -InstanceId '{device}' -Confirm:$false")
    wait(5)
    look("without the graphics driver")
    run(*shell, f"Enable-PnpDevice -InstanceId '{device}' -Confirm:$false")
wait(6)
look("with the graphics driver again")
camera(False)
camera(True)
look("and the camera starts again")

user32.PostMessageW(handle, 0x0010, None, None)  # WM_CLOSE
wait(1)
look("asked to close")
camera(False)
camera(True)
look("asked to close, and the camera starts again")
interface.close()
print(json.dumps(seen))
