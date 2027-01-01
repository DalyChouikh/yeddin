"""The spotlight over a white slide that fills the screen, for test_overlay.py: what is to be seen, and whether a click
reaches the slide. It moves the mouse! The last line is JSON."""

import json
import os
import sys
import time

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QCursor, QPainter, QRasterWindow

from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.bootstrap import build_pointer
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.domain.gestures import Pose
from yeddin.domain.ports import MouseButton
from yeddin.ui.app import App, Interface, prepare
from yeddin.ui.backend import Phase


class Slide(QRasterWindow):
    clicks = 0

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(0, 0, self.width(), self.height(), QColor("white"))
        painter.end()

    def mousePressEvent(self, _):
        self.clicks += 1


prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
interface = Interface(Settings(interface=InterfaceSettings(stay_explained=True)), lambda _: None)
backend, seen = interface.backend, {}


def show(pose, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        backend.doing.show(ControlStatus(ControlState.MOUSE, pose, features=object()))
        backend.frameChanged.emit()
        pause = time.monotonic() + 0.03
        while time.monotonic() < pause:
            app.processEvents()
            time.sleep(0.003)


def look(step):
    """How bright it is at the cursor, and far from it: a quarter of the way in from the left, and from the top."""
    picture = slide.screen().grabWindow(0).toImage()
    ratio = picture.width() / slide.screen().geometry().width()
    at = QCursor.pos() - slide.screen().geometry().topLeft()
    far = QPoint(at.x() // 4, at.y() // 4)
    seen[step] = [QColor(picture.pixel(round(p.x() * ratio), round(p.y() * ratio))).value() for p in (at, far)]
    print(step, seen[step], slide.screen().geometry(), interface.spotlight.window.geometry(), flush=True)


slide = Slide()
slide.showFullScreen()
slide.requestActivate()
interface.window.hide()
backend._set_phase(Phase.LIVE)
QCursor.setPos(slide.screen().geometry().center() + QPoint(23, 17))  # not under the cursor's own picture's tip
show(Pose.POINT, 2)
look("before")
interface.presenting.end()  # what it says by itself is told by front_desktop.py
interface.presenting.on_this_screen = True
show(Pose.POINT, 2)
look("pointing")
pointer = build_pointer()
pointer.press(MouseButton.LEFT)
show(Pose.PINCH_INDEX, 0.1)
pointer.release(MouseButton.LEFT)
show(Pose.PINCH_INDEX, 0.3)
look("clicking")
show(Pose.OPEN_PALM, 2)
look("open hand")
print(json.dumps({**seen, "clicks": slide.clicks}))
sys.stdout.flush()
os._exit(0)  # the picture of the hand above isn't one that the window can be closed with
