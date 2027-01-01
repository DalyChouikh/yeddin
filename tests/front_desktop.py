"""Opens an ordinary window and then one over the whole screen, and tells what Yeddin sees in front, for
test_overlay.py. The last line is JSON."""

import dataclasses
import json
import os
import sys
import time

from PySide6.QtGui import QGuiApplication, QRasterWindow

from yeddin.bootstrap import build_front

app = QGuiApplication(sys.argv)
front, seen = build_front(), {"process": os.path.basename(sys.executable)}  # noqa: PTH119


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


for name, show in (("ordinary", QRasterWindow.showNormal), ("whole screen", QRasterWindow.showFullScreen)):
    window = QRasterWindow()
    window.setTitle(f"Plans, {name}")
    window.resize(500, 300)
    show(window)
    window.raise_()
    window.requestActivate()
    wait(3)
    looked = front.look()
    seen[name] = looked and dataclasses.asdict(looked)
    print(name, looked, "focus", app.focusWindow(), flush=True)
    window.close()
    wait(1.5)
print(json.dumps(seen))
