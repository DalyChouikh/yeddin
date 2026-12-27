"""Where the text cursor is in Chrome, Edge and every other program made with Chromium, on Windows (ctypes only).

UI Automation knows more. But from the first question on, Chromium keeps a second description of the whole page for it,
until it is closed: a large page stood still for seconds, and some stayed slow (docs/DIFFICULTIES.md, 2026-12-27). Its
text cursor it tells anyone, for the magnifier, at no such cost. There is one only where something can be written.
"""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise ImportError("Windows only")

import ctypes
from ctypes import byref, c_int, c_long, c_uint32, c_void_p, wintypes
from typing import Any

from yeddin.application.keyboard import Box
from yeddin.infrastructure.win_com import RELEASE, Variant, call, guid

_ACCESSIBLE = "618736e0-3c3d-11cf-810c-00aa00389b71"  # IAccessible
_THE_CARET = 0xFFFFFFF8  # OBJID_CARET
_GET_STATE, _LOCATION = 14, 22  # places in its table of functions (oleacc.h)
_INVISIBLE = 0x8000
_ITSELF = Variant(kind=3, number=0)  # CHILDID_SELF
_TEXT_SHAPE, _OTHER_SHAPES = 32513, (32512, 32649)  # IDC_IBEAM; IDC_ARROW and IDC_HAND
_CHROMIUM = "Chrome_WidgetWin_"


class _Focus(ctypes.Structure):
    """GUITHREADINFO"""

    _fields_ = (
        ("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("active", c_void_p), ("focus", c_void_p),
        ("capture", c_void_p), ("menu", c_void_p), ("moved", c_void_p), ("caret", c_void_p), ("where", wintypes.RECT),
    )  # fmt: skip


class _Mouse(ctypes.Structure):
    """CURSORINFO"""

    _fields_ = (("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("shape", c_void_p), ("at", wintypes.POINT))


class CaretReader:
    """Use it from one thread, after COM was started there."""

    def __init__(self) -> None:
        self._user32 = u = ctypes.WinDLL("user32")
        u.GetForegroundWindow.restype = u.LoadCursorW.restype = c_void_p
        u.GetWindowThreadProcessId.argtypes = u.LoadCursorW.argtypes = (c_void_p, c_void_p)
        u.GetClassNameW.argtypes = (c_void_p, ctypes.c_wchar_p, c_int)
        u.IsHungAppWindow.argtypes = (c_void_p,)
        self._from_window = ctypes.WinDLL("oleacc").AccessibleObjectFromWindow
        self._from_window.argtypes = (c_void_p, c_uint32, c_void_p, c_void_p)
        self._shapes = {u.LoadCursorW(None, shape): shape == _TEXT_SHAPE for shape in (_TEXT_SHAPE, *_OTHER_SHAPES)}

    def over_text(self) -> bool | None:
        """Whether the mouse has the shape for text. None if it shows neither that nor its usual ones."""
        mouse = _Mouse(size=ctypes.sizeof(_Mouse))
        self._user32.GetCursorInfo(byref(mouse))
        return self._shapes.get(mouse.shape)

    def chromium(self, front: int) -> int | None:
        """The window that has the keyboard, if it is one of Chromium's. It may lie inside of the one in ``front``."""
        info = _Focus(size=ctypes.sizeof(_Focus))
        self._user32.GetGUIThreadInfo(self._user32.GetWindowThreadProcessId(front, None), byref(info))
        window = info.focus or front
        name = ctypes.create_unicode_buffer(64)
        self._user32.GetClassNameW(window, name, len(name))
        return window if name.value.startswith(_CHROMIUM) else None

    def read(self, window: int) -> Box | None:
        """The text cursor, or None if there is none."""
        thing: Any = c_void_p()
        if self._user32.IsHungAppWindow(window):
            return None
        if self._from_window(window, _THE_CARET, guid(_ACCESSIBLE), byref(thing)) or not thing:
            return None
        try:
            state = Variant()
            if call(thing, _GET_STATE, (Variant, c_void_p), _ITSELF, byref(state)) or state.number & _INVISIBLE:
                return None
            x, y, width, height = c_long(), c_long(), c_long(), c_long()
            places = tuple(byref(n) for n in (x, y, width, height))
            if call(thing, _LOCATION, (c_void_p,) * 4 + (Variant,), *places, _ITSELF):
                return None
            return x.value, y.value, x.value + width.value, y.value + height.value
        finally:
            call(thing, RELEASE, ())
