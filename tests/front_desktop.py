"""Another program opens an ordinary window and then one over the whole screen, and this one tells what Yeddin sees in
front, for test_overlay.py. The last line is JSON."""

import dataclasses
import json
import subprocess
import sys
import time

WINDOWS = ("ordinary", "whole screen")


def show() -> None:
    from PySide6.QtGui import QGuiApplication, QRasterWindow

    app = QGuiApplication(sys.argv)

    def wait(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    for name in WINDOWS:
        window = QRasterWindow()
        window.setTitle(f"Plans, {name}")
        window.resize(500, 300)
        window.showFullScreen() if name == "whole screen" else window.showNormal()
        window.raise_()
        window.requestActivate()
        wait(3)
        print(name, flush=True)
        wait(2)  # in which the other one looks
        window.close()
        wait(1.5)


def look() -> None:
    from yeddin.bootstrap import build_front

    front, seen = build_front(), {}
    with subprocess.Popen([sys.executable, __file__, "show"], stdout=subprocess.PIPE, text=True) as other:  # noqa: S603
        for line in other.stdout:
            looked = front.look()
            print(line.strip(), looked, flush=True)
            seen[line.strip()] = looked and dataclasses.asdict(looked)
    front.close()
    print(json.dumps(seen))


show() if sys.argv[1:] == ["show"] else look()
