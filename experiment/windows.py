# ruff: noqa
"""The real app on Windows, with pictures instead of a camera, downloads the real model: python windows.py OUT"""

import os, subprocess, sys, threading, time
from pathlib import Path
import numpy as np
from yeddin.infrastructure import camera as cam


class Pictures:
    def __init__(self, settings):
        r = np.random.default_rng(0)
        self._p = [r.integers(0, 255, (480, 640, 3), np.uint8) for _ in range(8)]
        self._n = 0
        self._t = time.perf_counter()

    def open(self): ...
    def close(self): ...

    description, rate = "pictures", 30.0

    def read(self):
        self._t = max(self._t + 1 / 30, time.perf_counter() - 0.1)
        time.sleep(max(self._t - time.perf_counter(), 0))
        self._n += 1
        return self._p[self._n % 8].copy()


cam.OpenCVCamera = Pictures
from yeddin.ui.app import App, Interface, prepare
from yeddin.core.settings import Settings
from yeddin.ui.self_test import _wait
from PySide6.QtCore import QTimer
import logging

logging.basicConfig(level=logging.INFO)
out = Path(sys.argv[1])
out.write_text("")
prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
interface = Interface(Settings(), lambda _: None)
interface.window.show()
probe = subprocess.Popen([sys.executable, "experiment/probe.py", str(out), str(os.getpid())])
gaps, last, frames = [], [time.perf_counter()], [0]


def tick():
    now = time.perf_counter()
    gaps.append(now - last[0] - 0.02)
    last[0] = now


beat = QTimer(interval=20)
beat.timeout.connect(tick)
beat.start()


def phase(name, seconds, until=None):
    gaps.clear()
    begin = time.time()
    n = interface.backend.fps
    while time.time() - begin < seconds and not (until and until()):
        _wait(250)
    g = sorted(gaps)
    print(
        f"PHASE {name} {begin:.1f} {time.time():.1f} own window late: median {g[len(g) // 2] * 1000:.0f} ms, worst {g[-1] * 1000:.0f} ms; {interface.backend.fps:.0f} fps, {interface.backend.latency:.0f} ms",
        flush=True,
    )


_wait(3000)
phase("window only", 14)
interface.backend.start()
_wait(3000)
phase("camera on", 16)
pack = interface.packs.packs[0]
for n in (1, 2, 3):
    pack.download()
    phase(f"download {n}", 240, lambda: not pack.loading)
    print("problem:", pack.property("problem"), "there:", pack.there, flush=True)
    phase(f"after {n}", 6)
    pack.remove()
phase("after all", 14)
probe.kill()
interface.close()
print("closed", flush=True)
os._exit(0)
