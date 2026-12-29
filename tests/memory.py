"""``python memory.py FOLDER``: the memory that only Yeddin uses, in MB, step by step. For test_speech_models.py.

It is what each system's own monitor of processes shows, or close to it.
"""

import ctypes
import json
import os
import sys
from pathlib import Path

import numpy as np

from yeddin.bootstrap import build_tracker
from yeddin.core.settings import Settings
from yeddin.domain.hand import Handedness
from yeddin.infrastructure.model_store import NEMOTRON, PARAKEET
from yeddin.infrastructure.nemotron import NemotronTranscriber
from yeddin.infrastructure.parakeet import ParakeetTranscriber
from yeddin.ui.app import App, Interface, prepare
from yeddin.ui.self_test import _wait


def on_a_mac(number):
    """One of the numbers in rusage_info_v4: 9 is ri_phys_footprint, 35 ri_interval_max_phys_footprint."""
    usage = (ctypes.c_uint64 * 40)()
    assert ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage(os.getpid(), 4, usage) == 0
    return round(usage[number] / 2**20)


def now():
    if sys.platform == "linux":
        lines = Path("/proc/self/smaps_rollup").read_text(encoding="ascii").splitlines()
        return round(sum(int(line.split()[1]) for line in lines if line.startswith("Private_")) / 1024)
    if sys.platform == "darwin":
        return on_a_mac(9)
    counters = (ctypes.c_size_t * 10)(80)  # PROCESS_MEMORY_COUNTERS_EX; the last is its PrivateUsage
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    assert kernel.K32GetProcessMemoryInfo(ctypes.c_void_p(kernel.GetCurrentProcess()), counters, 80)
    return round(counters[9] / 2**20)


prepare()
app = App(sys.argv)
app.setQuitOnLastWindowClosed(False)
interface = Interface(Settings(), lambda _: None)
_wait(1500)
steps = {"window": now()}
tracker = build_tracker(Settings())
picture = np.random.default_rng(0).integers(0, 255, (480, 640, 3), np.uint8)
for number in range(20):
    tracker.detect(picture, 33 * number, Handedness.RIGHT)
steps["hand tracker too"] = now()
noise = np.random.default_rng(0).normal(0, 0.02, 10 * 16_000).astype(np.float32)
for language, load, files in (("en", ParakeetTranscriber, PARAKEET), ("ar", NemotronTranscriber, NEMOTRON)):
    if sys.platform == "darwin":
        assert ctypes.CDLL("/usr/lib/libproc.dylib").proc_reset_footprint_interval(os.getpid()) == 0
    model = load((Path(sys.argv[1]) / files[0].filename).parent)
    used = [now()]
    for _ in range(3):
        model.read(noise, language)
        used.append(now())
    if sys.platform == "darwin":  # it may stop counting part of a model that it still has, so ask for the most
        steps[f"{language} as counted now and then"] = max(used)
        used.append(on_a_mac(35))
    steps[f"voice typing in {language}"] = max(used)
    model.close()
    steps[f"{language} closed"] = now()
tracker.close()
interface.close()
print(json.dumps(steps), flush=True)
os._exit(0)
