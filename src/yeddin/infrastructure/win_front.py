"""The window in front on Windows (ctypes, no third-party dependency). None of these questions reaches the other
program, so one that hangs doesn't hold Yeddin up."""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise ImportError("this is how Windows is asked")

import ctypes
from ctypes import byref, c_int, c_uint, c_void_p, wintypes

from yeddin.domain.ports import FrontWindow
from yeddin.infrastructure.win_layers import program_of

_STYLE, _CAPTION = -16, 0x00C00000  # GWL_STYLE, WS_CAPTION
_NEAREST = 2  # MONITOR_DEFAULTTONEAREST


class _Monitor(ctypes.Structure):
    _fields_ = (("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD))


class Win32Front:
    """Implements the ``WindowInFront`` port."""

    def __init__(self) -> None:
        u = self._user32 = ctypes.WinDLL("user32")
        u.GetForegroundWindow.restype = c_void_p
        u.GetClassNameW.argtypes = u.GetWindowTextW.argtypes = (c_void_p, ctypes.c_wchar_p, c_int)
        u.GetWindowLongW.argtypes = (c_void_p, c_int)
        u.GetWindowRect.argtypes = (c_void_p, c_void_p)
        u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = (c_void_p, c_uint), c_void_p
        u.GetMonitorInfoW.argtypes = (c_void_p, c_void_p)

    see_through = True

    def close(self) -> None:
        """Nothing to give back."""

    def look(self) -> FrontWindow | None:
        window = self._user32.GetForegroundWindow()
        if not window:
            return None
        title, kind = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(256)
        self._user32.GetWindowTextW(window, title, len(title))
        self._user32.GetClassNameW(window, kind, len(kind))
        framed = self._user32.GetWindowLongW(window, _STYLE) & _CAPTION == _CAPTION
        return FrontWindow(program_of(window), title.value, self._fills(window), kind.value, framed)

    def _fills(self, window: int) -> bool:
        place, monitor = wintypes.RECT(), _Monitor()
        monitor.size = ctypes.sizeof(monitor)
        self._user32.GetWindowRect(window, byref(place))
        self._user32.GetMonitorInfoW(self._user32.MonitorFromWindow(window, _NEAREST), byref(monitor))
        all_of_it = monitor.all
        return bool(
            place.left <= all_of_it.left
            and place.top <= all_of_it.top
            and place.right >= all_of_it.right
            and place.bottom >= all_of_it.bottom
        )
