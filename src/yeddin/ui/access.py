"""The questions whether Yeddin may use the camera and the microphone, which a Mac wants asked before they are opened.

Qt has this too (``QCameraPermission``), but its plugin isn't part of PySide6-Essentials, and without it Qt answers no.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

DENIED = "Yeddin may not use the camera. Switch it on in System Settings, under Privacy & Security, Camera."


class _Question(QObject):
    answered = Signal(bool)  # from the system's thread to this one


def with_camera_access(context: QObject, then: Callable[[bool], None]) -> None:
    """Calls ``then`` with the answer: at once where nobody has to be asked, else when the user has answered."""
    _with_access("CAMERA", context, then)


def with_microphone_access(context: QObject, then: Callable[[bool], None]) -> None:
    _with_access("MICROPHONE", context, then)


def _with_access(device: str, context: QObject, then: Callable[[bool], None]) -> None:
    # From source, macOS asks by itself, and names the terminal: Python gives no reason for wanting a camera.
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        then(True)
        return
    from yeddin.infrastructure.mac import Access, Device, access_to, ask_for

    if (access := access_to(Device[device])) is not Access.NOT_ASKED:
        then(access is Access.ALLOWED)
        return
    question = _Question(context)
    question.answered.connect(then)
    ask_for(Device[device], question.answered.emit)
