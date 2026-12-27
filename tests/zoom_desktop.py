"""A zoom on a real desktop, as the program under the cursor sees it. Prints JSON. It moves the mouse!

test_zoom.py runs it on its own, because the other tests draw without a screen.
"""

import json
import sys

from PySide6.QtCore import QEvent, QEventLoop, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QRasterWindow

from yeddin.bootstrap import build_pointer
from yeddin.domain.ports import ControlNotAllowedError


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Program(QRasterWindow):
    """Writes down every turn of the wheel, with the keys held to it, and every pinch on a trackpad."""

    def __init__(self):
        super().__init__()
        self.heard = []

    def event(self, event):
        if event.type() is QEvent.Type.Wheel:
            held = [key for key in Qt.KeyboardModifier if key.value and key in event.modifiers()]
            self.heard.append([" and ".join([*(key.name for key in held), "wheel"]), event.angleDelta().y()])
        elif event.type() is QEvent.Type.NativeGesture:
            self.heard.append([event.gestureType().name, event.value()])
        return super().event(event)


def main():
    app = QGuiApplication(sys.argv[:1])
    try:
        pointer = build_pointer()
    except ControlNotAllowedError as exc:
        print(json.dumps({"refused": str(exc)}))
        return
    screen = app.primaryScreen().geometry()
    program = Program()
    program.setGeometry(QRect(100, 100, 500, 400))
    program.show()
    program.raise_()
    program.requestActivate()
    wait(1500)
    pointer.move_to(300 / screen.width(), 300 / screen.height())
    wait(300)
    found = {}

    def step(name, *units):
        for each in units:
            pointer.zoom(each)
            wait(30)
        pointer.end_zoom()
        wait(300)
        found[name], program.heard = program.heard, []

    program.heard = []
    pointer.scroll(120)
    step("wheel before it")
    step("in", *[30] * 20)
    step("out", *[-30] * 40)
    pointer.scroll(120)
    wait(300)
    found["wheel after it"] = program.heard
    pointer.close()
    print(json.dumps(found))


if __name__ == "__main__":
    main()
