"""Whether the keyboard is in a text field, on Windows (ctypes, no third-party dependency). Programs made with Chromium
are asked for their text cursor only (``win_caret``), all others through UI Automation, as a screen reader does.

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
from ctypes import POINTER, byref, c_int, c_uint32, c_void_p, wintypes

from yeddin.application.keyboard import Box, caret_was_clicked
from yeddin.domain.ports import TextField
from yeddin.infrastructure.win_caret import CaretReader
from yeddin.infrastructure.win_com import RELEASE, VT_BOOL, VT_I4, Variant, call, guid

log = logging.getLogger(__name__)

_CLASS = "e22ad333-b25f-460c-83d0-0581107395c9"  # CUIAutomation8
_AUTOMATION2 = "34723aff-0c9d-49d0-9896-7ab52df8cd8a"  # IUIAutomation2
_TEXT_PATTERN = "32eba289-3583-42c9-9c59-3b6d9a1e9b6a"  # IUIAutomationTextPattern
_PATIENCE_MS = 1500
# Places in the tables of functions (UIAutomationClient.h).
_GET_FOCUSED_ELEMENT, _PUT_CONNECTION_TIMEOUT, _PUT_TRANSACTION_TIMEOUT = 8, 61, 63
_GET_PROPERTY, _GET_PATTERN_AS, _GET_RECTANGLE = 10, 14, 43
_GET_SELECTION, _GET_ELEMENT, _GET_ATTRIBUTE = 5, 4, 9  # of a text, of its selections, of one of them
# UIAutomationClient.h: properties and kinds of control
_KIND, _TAKES_KEYBOARD, _HAS_TEXT, _HAS_VALUE, _READ_ONLY = 30003, 30009, 30040, 30043, 30046
_EDIT, _DOCUMENT, _COMBO_BOX = 50004, 50030, 50003
_TEXT, _TEXT_READ_ONLY = 10014, 40015  # the text pattern, and an attribute of text


def _number(value: Variant) -> int:
    if value.kind == VT_BOOL:
        return int(value.number & 0xFFFF != 0)
    return int(value.number) if value.kind == VT_I4 else 0


class AutomationFields:
    """Implements the ``TextFields`` port on Windows. Ask from the thread that made it."""

    def __init__(self) -> None:
        ole = ctypes.WinDLL("ole32")
        ole.CoInitializeEx(None, 0)
        self._user32 = ctypes.WinDLL("user32")
        self._automation = c_void_p()
        failed = ole.CoCreateInstance(guid(_CLASS), None, 1, guid(_AUTOMATION2), byref(self._automation))
        if failed:
            raise OSError(f"UI Automation isn't there ({failed & 0xFFFFFFFF:#x})")
        for place in (_PUT_CONNECTION_TIMEOUT, _PUT_TRANSACTION_TIMEOUT):
            call(self._automation, place, (c_uint32,), _PATIENCE_MS)
        self._user32.GetForegroundWindow.restype = c_void_p
        self._user32.GetWindowThreadProcessId.argtypes = (c_void_p, POINTER(wintypes.DWORD))
        self._prepared: int | None = None
        self._carets = CaretReader()
        self._caret: Box | None = None  # as last seen
        self._caret_before: Box | None = None  # the last click
        self._click = (0, 0)
        self._over_text: bool | None = None

    def close(self) -> None:
        call(self._automation, RELEASE, ())

    def cursor(self) -> tuple[int, int]:
        at = wintypes.POINT()
        self._user32.GetCursorPos(byref(at))
        self._click, self._over_text = (at.x, at.y), self._carets.over_text()
        self._caret_before = self._caret
        return self._click

    def prepare(self) -> None:
        front = self._window_in_front()
        if front is None:
            return
        if window := self._carets.chromium(front):
            self._caret = self._carets.read(window)
        elif front != self._prepared:
            self._prepared = front
            self.focused()

    def _window_in_front(self) -> int | None:
        """None for Yeddin's own, which has no text fields."""
        window, process = self._user32.GetForegroundWindow(), wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(window, byref(process))
        return None if process.value == os.getpid() else window

    def focused(self) -> TextField | None:
        front = self._window_in_front()
        if front is None:
            return None
        if window := self._carets.chromium(front):
            return self._field_of(window)
        element = c_void_p()
        failed = call(self._automation, _GET_FOCUSED_ELEMENT, (c_void_p,), byref(element))
        if failed or not element:
            log.debug("UI Automation names nothing (%#x)", failed & 0xFFFFFFFF)
            return None
        try:
            return self._field(element)
        finally:
            call(element, RELEASE, ())

    def _field_of(self, window: int) -> TextField | None:
        """Where the field is it doesn't say, only where in it one writes."""
        self._caret = caret = self._carets.read(window)
        log.debug("The text cursor of this program: %s; the mouse over text: %s", caret, self._over_text)
        if caret is None:
            return None
        clicked = caret_was_clicked(caret, self._caret_before, self._click, over_text=self._over_text)
        return TextField() if clicked else TextField(*caret)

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
        call(element, _GET_RECTANGLE, (c_void_p,), byref(r))
        return TextField(r.left, r.top, r.right, r.bottom)

    def _property(self, element: c_void_p, name: int) -> int:
        value = Variant()
        if call(element, _GET_PROPERTY, (c_int, c_void_p), name, byref(value)):
            return 0
        return _number(value)

    def _text_is_writable(self, element: c_void_p) -> bool:
        """What a document that is only a text, like a letter in a word processor, says of the place of its caret."""
        text, ranges, caret = c_void_p(), c_void_p(), c_void_p()
        value = Variant()
        try:
            return (
                not call(element, _GET_PATTERN_AS, (c_int, c_void_p, c_void_p), _TEXT, guid(_TEXT_PATTERN), byref(text))
                and bool(text)
                and not call(text, _GET_SELECTION, (c_void_p,), byref(ranges))
                and bool(ranges)
                and not call(ranges, _GET_ELEMENT, (c_int, c_void_p), 0, byref(caret))
                and bool(caret)
                and not call(caret, _GET_ATTRIBUTE, (c_int, c_void_p), _TEXT_READ_ONLY, byref(value))
                and value.kind == VT_BOOL
                and not _number(value)
            )
        finally:
            for thing in (caret, ranges, text):
                if thing:
                    call(thing, RELEASE, ())
