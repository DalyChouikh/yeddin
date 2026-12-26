"""Which kind of desktop Yeddin runs on, and how it got there, where that makes a difference."""

from __future__ import annotations

import os
import sys
from functools import cache
from pathlib import Path

from yeddin import APP_NAME


def on_wayland() -> bool:
    """A Wayland session, also when this program's own windows go through X11 (see ``yeddin.ui.app.prepare``)."""
    return sys.platform == "linux" and (
        bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"
    )


@cache
def from_store() -> bool:
    """Whether the Microsoft Store installed this copy. The Store then updates it too."""
    if sys.platform != "win32":
        return False
    import ctypes

    length = ctypes.c_uint32(256)
    name = ctypes.create_unicode_buffer(length.value)
    refused = ctypes.WinDLL("kernel32").GetCurrentPackageFullName(ctypes.byref(length), name)
    # The name, because Python from the Store has a package of its own.
    return not refused and "yeddin" in name.value.lower()


def name_on_windows(icon: Path) -> None:
    """Windows puts the running program's name on notifications, and its icon in the taskbar. The packaged app is
    Yeddin.exe, but started from the source it would be Python."""
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return
    import ctypes
    import winreg

    own = "Yeddin.Source"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{own}") as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(icon))
    ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID(own)
