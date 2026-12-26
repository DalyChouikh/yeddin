"""Whether the keyboard is in a text field, on Windows: asks UI Automation, as a screen reader does (ctypes, no
third-party dependency).

Every question goes to the app in front, which answers when it can. One that hangs would hold the asker up, so
UI Automation gives up after a moment, and Yeddin asks from a thread of its own.
"""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise ImportError("UI Automation only exists on Windows")

import ctypes
import logging
import os
import uuid
from ctypes import POINTER, byref, c_int, c_long, c_uint32, c_void_p, wintypes
from typing import Any

from yeddin.domain.ports import TextField

log = logging.getLogger(__name__)

_CLASS = "e22ad333-b25f-460c-83d0-0581107395c9"  # CUIAutomation8
_AUTOMATION2 = "34723aff-0c9d-49d0-9896-7ab52df8cd8a"  # IUIAutomation2
_TEXT_PATTERN = "32eba289-3583-42c9-9c59-3b6d9a1e9b6a"  # IUIAutomationTextPattern
_PATIENCE_MS = 1500
# Places in the tables of functions (UIAutomationClient.h).
_RELEASE = 2
_GET_FOCUSED_ELEMENT, _PUT_CONNECTION_TIMEOUT, _PUT_TRANSACTION_TIMEOUT = 8, 61, 63
_GET_PROPERTY, _GET_PATTERN_AS, _GET_RECTANGLE = 10, 14, 43
_GET_SELECTION, _GET_ELEMENT, _GET_ATTRIBUTE = 5, 4, 9  # of a text, of its selections, of one of them
# UIAutomationClient.h: properties and kinds of control
_KIND, _TAKES_KEYBOARD, _HAS_TEXT, _HAS_VALUE, _READ_ONLY = 30003, 30009, 30040, 30043, 30046
_EDIT, _DOCUMENT, _COMBO_BOX = 50004, 50030, 50003
_TEXT, _TEXT_READ_ONLY = 10014, 40015  # the text pattern, and an attribute of text
_VT_I4, _VT_BOOL = 3, 11


class _Variant(ctypes.Structure):
    """VARIANT, for a number or a truth value."""

    _fields_ = (("kind", ctypes.c_ushort), ("_", ctypes.c_ushort * 3), ("number", c_long), ("rest", c_void_p * 2))


def _guid(text: str) -> Any:
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _number(value: _Variant) -> int:
    if value.kind == _VT_BOOL:
        return int(value.number & 0xFFFF != 0)
    return int(value.number) if value.kind == _VT_I4 else 0


def _call(thing: c_void_p, place: int, types: tuple[Any, ...], *args: Any) -> int:
    """Call the function at ``place`` in a COM object's table. 0 is success."""
    table = ctypes.cast(thing, POINTER(POINTER(c_void_p))).contents
    return int(ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[place] or 0)(thing, *args))


class AutomationFields:
    """Implements the ``TextFields`` port on Windows. Ask from the thread that made it."""

    def __init__(self) -> None:
        ole = ctypes.WinDLL("ole32")
        ole.CoInitializeEx(None, 0)
        self._user32 = ctypes.WinDLL("user32")
        self._automation = c_void_p()
        failed = ole.CoCreateInstance(_guid(_CLASS), None, 1, _guid(_AUTOMATION2), byref(self._automation))
        if failed:
            raise OSError(f"UI Automation isn't there ({failed & 0xFFFFFFFF:#x})")
        for place in (_PUT_CONNECTION_TIMEOUT, _PUT_TRANSACTION_TIMEOUT):
            _call(self._automation, place, (c_uint32,), _PATIENCE_MS)
        self._user32.GetForegroundWindow.restype = c_void_p
        self._user32.GetWindowThreadProcessId.argtypes = (c_void_p, POINTER(wintypes.DWORD))
        self._prepared: int | None = None

    def close(self) -> None:
        _call(self._automation, _RELEASE, ())

    def cursor(self) -> tuple[int, int]:
        at = wintypes.POINT()
        self._user32.GetCursorPos(byref(at))
        return at.x, at.y

    def prepare(self) -> None:
        if (front := self._window_in_front()) not in (None, self._prepared):
            self._prepared = front
            self.focused()

    def _window_in_front(self) -> int | None:
        """None for Yeddin's own, which has no text fields."""
        window, process = self._user32.GetForegroundWindow(), wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(window, byref(process))
        return None if process.value == os.getpid() else window

    def focused(self) -> TextField | None:
        if self._window_in_front() is None:
            return None
        element = c_void_p()
        failed = _call(self._automation, _GET_FOCUSED_ELEMENT, (c_void_p,), byref(element))
        if failed or not element:
            log.debug("UI Automation names nothing (%#x)", failed & 0xFFFFFFFF)
            return None
        try:
            return self._field(element)
        finally:
            _call(element, _RELEASE, ())

    def _field(self, element: c_void_p) -> TextField | None:
        kind = self._property(element, _KIND)
        has_text = bool(self._property(element, _HAS_TEXT))
        if self._property(element, _HAS_VALUE):  # a web page is a document that can't be written in
            writable = kind in (_EDIT, _DOCUMENT) or (kind == _COMBO_BOX and has_text)
            writable = writable and not self._property(element, _READ_ONLY)
        else:  # the editors of some web pages are only a group with a text
            writable = kind == _EDIT or (has_text and self._text_is_writable(element))
        log.debug("The keyboard is in a control of kind %s, writable: %s", kind, writable)
        if not writable or not self._property(element, _TAKES_KEYBOARD):
            return None
        r = wintypes.RECT()
        _call(element, _GET_RECTANGLE, (c_void_p,), byref(r))
        return TextField(r.left, r.top, r.right, r.bottom)

    def _property(self, element: c_void_p, name: int) -> int:
        value = _Variant()
        if _call(element, _GET_PROPERTY, (c_int, c_void_p), name, byref(value)):
            return 0
        return _number(value)

    def _text_is_writable(self, element: c_void_p) -> bool:
        """What a document that is only a text, like a letter in a word processor, says of the place of its caret."""
        text, ranges, caret = c_void_p(), c_void_p(), c_void_p()
        value = _Variant()
        try:
            return (
                not _call(
                    element, _GET_PATTERN_AS, (c_int, c_void_p, c_void_p), _TEXT, _guid(_TEXT_PATTERN), byref(text)
                )
                and bool(text)
                and not _call(text, _GET_SELECTION, (c_void_p,), byref(ranges))
                and bool(ranges)
                and not _call(ranges, _GET_ELEMENT, (c_int, c_void_p), 0, byref(caret))
                and bool(caret)
                and not _call(caret, _GET_ATTRIBUTE, (c_int, c_void_p), _TEXT_READ_ONLY, byref(value))
                and value.kind == _VT_BOOL
                and not _number(value)
            )
        finally:
            for thing in (caret, ranges, text):
                if thing:
                    _call(thing, _RELEASE, ())
