"""MediaPipe without its reports.

MediaPipe tells Google each time it ran: its version, the system, for how long, how many pictures and how fast. There is
no option against it. Yeddin promises that nothing leaves the computer, so it uses a copy whose address isn't one: every
system refuses it before a connection is made, and at once. The packaged app brings such a copy along
(``installer/build.py``); started from its source, Yeddin makes one.
"""

from __future__ import annotations

import ctypes
import logging
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import mediapipe
from mediapipe.tasks.python.core import mediapipe_c_bindings

from yeddin.core.paths import data_dir

log = logging.getLogger(__name__)

#: Both have to be equally long.
_REPORTS_TO, _NOWHERE = b"https://play.googleapis.com/log", b"off://yeddin-sends-it-to-nobody"


def quiet_copy(folder: Path) -> Path:
    """MediaPipe's library in ``folder``, unable to report."""
    [library] = (Path(mediapipe.__file__).parent / "tasks" / "c").glob("libmediapipe.*")
    content = library.read_bytes()
    if content.count(_REPORTS_TO) != 1 or len(_REPORTS_TO) != len(_NOWHERE):
        raise RuntimeError(f"{library.name} has changed: find out where it sends its reports now")
    folder.mkdir(parents=True, exist_ok=True)
    part, copy = folder / f"{library.name}.part", folder / library.name
    part.write_bytes(content.replace(_REPORTS_TO, _NOWHERE))
    if sys.platform == "darwin":  # a Mac only loads what is signed, by whomever
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", part], check=True, capture_output=True)  # noqa: S603
    part.replace(copy)
    return copy


def use_quiet_copy() -> None:
    """To be called before MediaPipe is used for the first time."""
    if getattr(sys, "frozen", False) or mediapipe_c_bindings._shared_lib is not None:
        return
    folder = data_dir() / "mediapipe" / version("mediapipe")
    copies = [file for file in folder.glob("libmediapipe.*") if file.suffix != ".part"]
    if not copies:
        shutil.rmtree(folder.parent, ignore_errors=True)  # those of other versions
        copies = [quiet_copy(folder)]
        log.info("MediaPipe can't report to Google any more")
    mediapipe_c_bindings._shared_lib = ctypes.CDLL(str(copies[0]))
