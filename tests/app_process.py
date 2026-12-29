"""Yeddin as its own process, for test_closing.py: python app_process.py WHAT, with a camera that shows nothing.

WHAT is a list of words: "camera" turns it on, "stuck" makes its driver hang, "early" doesn't wait for it, "tray"
pretends there is a place for the icon (without a screen there is none), "quit" chooses Quit for the close button. Then
the window is closed as its X does it, and what happens is printed line by line.
"""

import sys
import threading
import time

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, QTimer

import yeddin.infrastructure.camera as camera_module
from yeddin.core.logging_setup import configure_logging
from yeddin.core.paths import settings_file
from yeddin.core.settings import InterfaceSettings, Settings, UpdateSettings
from yeddin.infrastructure.no_output import NullKeys, NullPointer
from yeddin.ui import app as app_module

WHAT = set(sys.argv[1:])


def say(text):
    print(text, flush=True)


class Camera:
    description = "nothing"
    rate = 30.0
    hangs = threading.Event()

    def __init__(self, _): ...

    def open(self):
        say("camera on")

    def close(self):
        say("camera off")

    def read(self):
        time.sleep(1 / 30)
        if "stuck" in WHAT:
            say("camera hangs")
            self.hangs.set()
            time.sleep(3600)
        return np.zeros((480, 640, 3), np.uint8)


class Interface(app_module.Interface):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.backend.has_tray = lambda: "tray" in WHAT
        self.window.visibleChanged.connect(lambda shown: say("window shown" if shown else "window hidden"))
        self.started = time.monotonic()
        self.wait = QTimer(self.backend, interval=50)
        self.wait.timeout.connect(self.when_ready)
        if "camera" in WHAT:
            self.backend.toggle()
        self.wait.start()

    def when_ready(self):
        if "early" in WHAT:
            ready = time.monotonic() - self.started > 2
        elif "stuck" in WHAT:
            ready = Camera.hangs.is_set()
        else:
            ready = "camera" not in WHAT or self.backend.live
        if ready:
            self.wait.stop()
            say("closing the window")
            self.window.close()
            QTimer.singleShot(300, lambda: say("still there"))
            threading.Thread(target=self.obey, daemon=True).start()

    def obey(self):
        """Do what the test writes: "quit" as from the icon's menu, "end" as the system does (Command-Q, log out)."""
        for line in sys.stdin:
            word = line.strip()
            if word == "end":
                QCoreApplication.postEvent(QCoreApplication.instance(), QEvent(QEvent.Type.Quit))
            elif word == "quit":
                QTimer.singleShot(0, QCoreApplication.instance(), self.tray.menu.actions()[-1].trigger)


camera_module.OpenCVCamera = Camera
app_module.Interface = Interface
if __name__ == "__main__":
    import yeddin.bootstrap

    configure_logging()
    yeddin.bootstrap.build_pointer, yeddin.bootstrap.build_keys = NullPointer, NullKeys
    settings = Settings(
        interface=InterfaceSettings(stay_when_closed="quit" not in WHAT), updates=UpdateSettings(check=False)
    )
    code = app_module.run_gui(settings, settings_file())
    say(f"run_gui ended with {code}")
    sys.exit(code)
