"""Whether the keyboard is in a text field, on a Mac: asks Apple's accessibility interface, as VoiceOver does. It needs
the permission that Yeddin already has for the mouse."""

from __future__ import annotations

import sys

if sys.platform != "darwin":
    raise ImportError("This interface only exists on a Mac")

import ctypes
import logging
import os
from ctypes import CDLL, POINTER, byref, c_bool, c_float, c_int32, c_long, c_uint32, c_void_p
from functools import cache

from yeddin.domain.ports import TextField
from yeddin.infrastructure import mac

log = logging.getLogger(__name__)

_PATIENCE_S = 1.5
_ROLES = {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField"}
_POINT, _SIZE = 1, 2  # AXValueType
_UTF8 = 0x08000100


@cache
def _ax() -> CDLL:
    a = CDLL(mac._FRAMEWORKS.format("ApplicationServices"))
    a.AXUIElementCreateApplication.argtypes, a.AXUIElementCreateApplication.restype = (c_int32,), c_void_p
    a.AXUIElementSetMessagingTimeout.argtypes = (c_void_p, c_float)
    a.AXUIElementCopyAttributeValue.argtypes = (c_void_p, c_void_p, POINTER(c_void_p))
    a.AXUIElementCopyAttributeValue.restype = c_int32
    a.AXUIElementIsAttributeSettable.argtypes = (c_void_p, c_void_p, POINTER(ctypes.c_ubyte))
    a.AXUIElementIsAttributeSettable.restype = c_int32
    a.AXValueGetValue.argtypes, a.AXValueGetValue.restype = (c_void_p, c_uint32, c_void_p), c_bool
    a.CFStringCreateWithCString.argtypes = (c_void_p, ctypes.c_char_p, c_uint32)
    a.CFStringCreateWithCString.restype = c_void_p
    a.CFStringGetCString.argtypes = (c_void_p, ctypes.c_char_p, c_long, c_uint32)
    a.CFStringGetCString.restype = ctypes.c_ubyte
    a.CFRelease.argtypes, a.CFRelease.restype = (c_void_p,), None
    return a


@cache
def _name(text: str) -> int:
    return int(_ax().CFStringCreateWithCString(None, text.encode(), _UTF8))


def release(element: int) -> None:
    _ax().CFRelease(element)


def _app(process: int) -> int:
    app = _ax().AXUIElementCreateApplication(process)
    _ax().AXUIElementSetMessagingTimeout(app, _PATIENCE_S)
    return int(app)


def attribute(element: int, name: str) -> int | None:
    """What ``element`` says about itself, to be released."""
    value = c_void_p()
    failed = _ax().AXUIElementCopyAttributeValue(element, _name(name), byref(value))
    if failed or not value.value:
        log.debug("No %s (%d)", name, failed)
        return None
    return value.value


def attribute_text(element: int, name: str) -> str:
    value = attribute(element, name)
    if value is None:
        return ""
    text = ctypes.create_string_buffer(1024)
    _ax().CFStringGetCString(value, text, len(text), _UTF8)
    release(value)
    return text.value.decode("utf-8", "replace")


def focused_window(process: int) -> int | None:
    """The window of this program that has the keyboard, to be released."""
    app = _app(process)
    window = attribute(app, "AXFocusedWindow")
    release(app)
    return window


class AccessibilityFields:
    """Implements the ``TextFields`` port on a Mac."""

    def __init__(self) -> None:
        self._prepared = 0

    def close(self) -> None:
        """Nothing to give back."""

    def cursor(self) -> tuple[int, int]:
        x, y = mac.cursor()
        return int(x), int(y)

    def prepare(self) -> None:
        front = mac.app_in_front()
        if front in (0, self._prepared, os.getpid()):
            return
        self._prepared = front
        app = _app(front)
        attribute_text(app, "AXRole")  # Chrome and its relatives take this as a sign that somebody will ask for more
        release(app)

    def focused(self) -> TextField | None:
        self.prepare()
        front = mac.app_in_front()
        if front in (0, os.getpid()):  # Yeddin has no text fields, and would have to answer from this thread
            return None
        app = _app(front)  # not the whole system: asking that fails on macOS 15 (-25204)
        element = attribute(app, "AXFocusedUIElement")
        release(app)
        if element is None:
            return None
        try:
            role = attribute_text(element, "AXRole")
            settable = ctypes.c_ubyte()
            _ax().AXUIElementIsAttributeSettable(element, _name("AXValue"), byref(settable))
            log.debug("The keyboard is in a control of kind %s, writable: %s", role, bool(settable))
            if role not in _ROLES or not settable:
                return None
            return self._place(element)
        finally:
            release(element)

    def _place(self, element: int) -> TextField:
        numbers = []
        for name, kind in (("AXPosition", _POINT), ("AXSize", _SIZE)):
            value = attribute(element, name)
            if value is None:
                return TextField()
            pair = (ctypes.c_double * 2)()
            _ax().AXValueGetValue(value, kind, pair)
            release(value)
            numbers += [int(n) for n in pair]
        x, y, width, height = numbers
        return TextField(x, y, x + width, y + height)
