"""Yeddin's mouse, keys, shortcut and overlay on a real Mac desktop, as another program sees them. Prints JSON.

test_mac_io.py runs it on its own, because the other tests draw without a screen. It moves the mouse!
"""

import json
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QEventLoop, QLocale, QRect, Qt, QTimer
from PySide6.QtGui import QRasterWindow
from PySide6.QtWidgets import QApplication

from yeddin.domain.ports import ControlNotAllowedError, MouseButton, SystemKey
from yeddin.infrastructure import mac
from yeddin.ui.app import Interface, prepare
from yeddin.ui.backend import Phase


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Program(QRasterWindow):
    """Another program: writes down what reaches it."""

    def __init__(self):
        super().__init__()
        self.heard = []

    def event(self, event):
        kind = event.type()
        names = {QEvent.Type.MouseButtonPress: "press", QEvent.Type.MouseButtonRelease: "release",
                 QEvent.Type.MouseButtonDblClick: "double"}  # fmt: skip
        if kind in names:
            at = event.globalPosition()
            self.heard.append([names[kind], event.button().name, round(at.x()), round(at.y())])
        elif kind is QEvent.Type.MouseMove and event.buttons() != Qt.MouseButton.NoButton:
            self.heard.append(["drag", event.buttons().name])
        elif kind is QEvent.Type.Wheel:
            self.heard.append(["wheel", event.pixelDelta().y()])
        elif kind is QEvent.Type.KeyPress:
            self.heard.append(["key", Qt.Key(event.key()).name])
        return super().event(event)


def volume():
    said = subprocess.run(
        ["/usr/bin/osascript", "-e", "output volume of (get volume settings)"],
        capture_output=True,
        text=True,
        check=False,
    )
    return said.stdout.strip()


def main():  # noqa: PLR0915 - one desktop, one visit
    prepare()
    app = QApplication(sys.argv[:1])
    found = {"allowed": mac.may_control(), "platform": app.platformName()}
    try:
        pointer = mac.QuartzPointer()
    except ControlNotAllowedError as exc:
        print(json.dumps({**found, "refused": str(exc)}))
        return
    screen = app.primaryScreen().geometry()
    program = Program()
    program.setGeometry(QRect(200, 200, 600, 400))
    program.show()
    program.raise_()
    program.requestActivate()
    wait(1500)

    def go(x, y):
        pointer.move_to(x / (screen.width() - 1), y / (screen.height() - 1))
        wait(60)

    def click(button=MouseButton.LEFT):
        pointer.press(button)
        wait(40)
        pointer.release(button)
        wait(40)

    places = []
    for x, y in ((0, 0), (screen.width() - 1, screen.height() - 1), (300, 300)):
        go(x, y)
        places.append([[x, y], list(mac.cursor())])
    found["places"] = places

    def heard():
        wait(300)
        events, program.heard = program.heard, []
        return events

    click()  # brings the program to the front
    time.sleep(0.7)
    heard()
    click()
    click()
    found["double click"] = heard()
    wait(700)
    click(MouseButton.RIGHT)
    found["right click"] = heard()
    pointer.press(MouseButton.LEFT)
    go(350, 300)
    go(400, 320)
    pointer.release(MouseButton.LEFT)
    found["drag"] = heard()
    pointer.scroll(120)
    found["wheel up"] = heard()
    pointer.scroll(-240)
    found["wheel down"] = heard()

    keys = mac.QuartzKeys()
    keys.tap(SystemKey.NEXT_PAGE)
    keys.tap(SystemKey.PREVIOUS_PAGE)
    found["pages"] = heard()
    before = volume()
    for _ in range(3):
        keys.tap(SystemKey.VOLUME_DOWN)
        wait(150)
    lower = volume()
    for _ in range(2):
        keys.tap(SystemKey.VOLUME_UP)
        wait(150)
    found["volume"] = [before, lower, volume()]
    keys.tap(SystemKey.NEXT_TRACK)

    pressed = []
    shortcut = mac.MacHotkey(frozenset({"ctrl", "alt"}), "G", lambda: pressed.append(1))
    found["shortcut registered"] = shortcut.start()
    quartz = mac._quartz()
    quartz.CGEventSetFlags.argtypes = (mac.c_void_p, mac.ctypes.c_uint64)
    for down in (True, False):
        event = quartz.CGEventCreateKeyboardEvent(None, mac._KEY_CODES["G"], down)
        quartz.CGEventSetFlags(event, 0x40000 | 0x80000)  # control, option
        mac._post(event)
    for modifier in (59, 58):  # control and option are let go, or the Mac has them held in every test after this
        event = quartz.CGEventCreateKeyboardEvent(None, modifier, False)
        quartz.CGEventSetFlags(event, 0)
        mac._post(event)
    wait(400)
    found["shortcut"] = len(pressed)
    shortcut.stop()

    from yeddin.application.gesture_control import ControlState, ControlStatus
    from yeddin.core.settings import Settings
    from yeddin.domain.gestures import Pose

    interface = Interface(Settings(), lambda _: None)
    interface.backend._set_phase(Phase.LIVE)
    interface.backend.doing.show(ControlStatus(ControlState.MOUSE, Pose.POINT))
    interface.window.showMinimized()
    program.requestActivate()
    wait(2500)
    edges, waited = interface.overlay.edges, 0
    while not edges._strips and waited < 15000:  # a busy machine can be late with the first frames
        wait(250)
        waited += 250
    if not edges._strips:
        island = {n: str(interface.island.property(n)) for n in ("visible", "wanted", "edgeOpacity", "status")}
        raise SystemExit(f"no edges on the screens after {2500 + waited} ms: {island}, screens {app.screens()}")
    levels = [
        mac.send(mac.send(int(w.winId()), "window"), "level", returns=mac.c_long)
        for w in (interface.island, *next(iter(edges._strips.values())))
    ]
    found["overlay levels"] = levels
    if len(sys.argv) > 1:
        subprocess.run(  # noqa: S603
            ["/usr/sbin/screencapture", "-x", str(Path(sys.argv[1]) / "desktop.png")], check=False
        )
    at = interface.island.geometry()
    go(at.center().x(), at.bottom() - 30)
    found["under the capsule"] = [type(w).__name__ for w in [app.topLevelAt(at.center())] if w]
    found["menu"] = mac.name_menu({"Services": "Services", "Hide Others": "Masquer les autres"})
    found["languages"] = [mac.languages(), list(QLocale.system().uiLanguages())]
    interface.close()
    print(json.dumps(found))
    if len(sys.argv) > 1:
        (Path(sys.argv[1]) / "desktop.json").write_text(json.dumps(found), encoding="utf-8")


if __name__ == "__main__":
    main()
