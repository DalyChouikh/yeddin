"""Keeps a window in sight on Windows (ctypes, no third-party dependency).

Windows stacks its windows in layers, and those of its own search and Start menu are above the highest that an app
can ask for: "always on top" doesn't reach them. Only a signed program that Windows trusts as an assistive technology
(uiAccess) may go higher. So the search window isn't covered, it is made less high: it then ends where the keyboard
begins, and its first results stay above it. It takes what is typed all the same. Measured on Windows Server 2025, the
same system as Windows 11 24H2 (docs/DIFFICULTIES.md, 2026-12-26).
"""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise ImportError("these layers only exist on Windows")

import ctypes
import logging
import os
from ctypes import byref, c_int, c_uint, c_void_p, wintypes

log = logging.getLogger(__name__)

_SEARCH = "SearchHost.exe"
_TOPMOST = -1  # HWND_TOPMOST
_KEEP_SIZE, _KEEP_PLACE, _KEEP_ORDER, _STAY_INACTIVE = 0x1, 0x2, 0x4, 0x10  # SetWindowPos: SWP_...
_SET_WINDOW_POS = (c_void_p, c_void_p, c_int, c_int, c_int, c_int, c_uint)
_ROOT = 2  # GetAncestor: GA_ROOT
_LIMITED_INFORMATION = 0x1000  # OpenProcess: PROCESS_QUERY_LIMITED_INFORMATION
_COLUMNS, _ROWS = 7, 3  # where the window is looked at
_GAP = 8  # pixels between the search window and the keyboard
_LEAST = 160  # pixels: less of the search window is of no use


def put_on_top(window: int) -> None:
    """Over the windows of other programs that stay on top too, and one of those again if Windows has made it an
    ordinary one."""
    user32 = ctypes.WinDLL("user32")
    user32.SetWindowPos.argtypes = _SET_WINDOW_POS
    user32.SetWindowPos(window, _TOPMOST, 0, 0, 0, 0, _KEEP_SIZE | _KEEP_PLACE | _STAY_INACTIVE)


def _process_of(window: int) -> int:
    user32, process = ctypes.WinDLL("user32"), wintypes.DWORD()
    user32.GetWindowThreadProcessId.argtypes = (c_void_p, c_void_p)
    user32.GetWindowThreadProcessId(window, byref(process))
    return process.value


def program_of(window: int) -> str:
    """The file of the program that a window belongs to, like "chrome.exe"; empty if Windows doesn't tell."""
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = c_void_p
    k.CloseHandle.argtypes = (c_void_p,)
    k.QueryFullProcessImageNameW.argtypes = (c_void_p, c_uint, ctypes.c_wchar_p, c_void_p)
    handle = k.OpenProcess(_LIMITED_INFORMATION, False, _process_of(window))
    if not handle:
        return ""
    name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    k.QueryFullProcessImageNameW(handle, 0, name, byref(size))
    k.CloseHandle(handle)
    return name.value.rpartition("\\")[2]


class Layers:
    """Implements the ``WindowLayers`` port for one window."""

    def __init__(self, window: int) -> None:
        self._window = window
        self._lowered: tuple[int, int] | None = None  # the search window, and its bottom edge before
        u = self._user32 = ctypes.WinDLL("user32")
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = (wintypes.POINT,), c_void_p
        u.GetAncestor.argtypes, u.GetAncestor.restype = (c_void_p, c_uint), c_void_p
        u.GetWindowRect.argtypes = (c_void_p, c_void_p)
        u.IsWindowVisible.argtypes = (c_void_p,)
        u.SetWindowPos.argtypes = _SET_WINDOW_POS

    def keep_in_sight(self) -> None:
        """Bring the window up if others cover it. It never takes the keyboard from the program in front."""
        above = self._above()
        if len(above) * 2 > _COLUMNS * _ROWS:  # a menu that only laps over it is left alone
            flags = _KEEP_SIZE | _KEEP_PLACE | _STAY_INACTIVE
            self._user32.SetWindowPos(self._window, _TOPMOST, 0, 0, 0, 0, flags)
            above = self._above()
        for window in set(above):
            if program_of(window) == _SEARCH:
                self._lower(window)

    def give_back(self) -> None:
        """The room that was taken from the search window, if it is still open."""
        if self._lowered is None:
            return
        window, bottom = self._lowered
        self._lowered = None
        if self._user32.IsWindowVisible(window):
            left, top, right, _ = self._place(window)
            self._resize(window, right - left, bottom - top)

    def _above(self) -> list[int]:
        """The windows of other programs that are seen where this one is, once for each point looked at."""
        left, top, right, bottom = self._place(self._window)
        found = []
        for i in range(_COLUMNS):
            for j in range(_ROWS):
                x = left + (right - left) * (2 * i + 1) // (2 * _COLUMNS)
                y = top + (bottom - top) * (2 * j + 1) // (2 * _ROWS)
                window = self._user32.GetAncestor(self._user32.WindowFromPoint(wintypes.POINT(x, y)), _ROOT)
                if window and window != self._window and not self._is_ours(window):
                    found.append(window)
        return found

    def _lower(self, window: int) -> None:
        left, top, right, bottom = self._place(window)
        height = self._place(self._window)[1] - _GAP - top
        if height < _LEAST:
            return
        if self._lowered is None or self._lowered[0] != window:
            self._lowered = window, bottom
        log.debug("The search window ends above the keyboard now, %d pixels high", height)
        self._resize(window, right - left, height)

    def _resize(self, window: int, width: int, height: int) -> None:
        # Never its place: Windows works out its height anew each time it opens, but keeps the place it was given.
        self._user32.SetWindowPos(window, None, 0, 0, width, height, _KEEP_PLACE | _KEEP_ORDER | _STAY_INACTIVE)

    def _place(self, window: int) -> tuple[int, int, int, int]:
        r = wintypes.RECT()
        self._user32.GetWindowRect(window, byref(r))
        return r.left, r.top, r.right, r.bottom

    def _is_ours(self, window: int) -> bool:
        return _process_of(window) == os.getpid()
