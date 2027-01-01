"""The window in front on an X11 desktop (XCB through ctypes). On a Wayland desktop this sees only the programs that
still use X11, and nothing while another one is in front.

XCB rather than Xlib, which ends the whole program when a window has closed between two questions about it.
"""

from __future__ import annotations

import sys

if sys.platform != "linux":
    raise ImportError("X11 is only used on Linux")

import ctypes
from ctypes import POINTER, c_char_p, c_int, c_uint, c_uint8, c_uint16, c_uint32, c_void_p
from pathlib import Path
from typing import Any

from yeddin.domain.ports import FrontWindow

_ANY = 0
_LONGS = 256  # of a property, at most: 1 KB


class _Screens(ctypes.Structure):
    _fields_ = (("data", POINTER(c_uint32)), ("rem", c_int), ("index", c_int))  # a screen begins with its root window


class _Cookie(ctypes.Structure):
    _fields_ = (("sequence", c_uint),)


class _Answer(ctypes.Structure):
    """To a question whose answer is one number: an atom or a window."""

    _fields_ = (
        ("response", c_uint8), ("pad", c_uint8), ("sequence", c_uint16), ("length", c_uint32), ("value", c_uint32),
    )  # fmt: skip


def _library() -> ctypes.CDLL:
    x = ctypes.CDLL("libxcb.so.1")
    x.xcb_connect.argtypes, x.xcb_connect.restype = (c_char_p, c_void_p), c_void_p
    x.xcb_connection_has_error.argtypes = x.xcb_disconnect.argtypes = x.xcb_get_setup.argtypes = (c_void_p,)
    x.xcb_get_setup.restype = c_void_p
    x.xcb_setup_roots_iterator.argtypes, x.xcb_setup_roots_iterator.restype = (c_void_p,), _Screens
    x.xcb_intern_atom.argtypes = (c_void_p, c_uint8, c_uint16, c_char_p)
    x.xcb_get_selection_owner.argtypes, x.xcb_get_selection_owner.restype = (c_void_p, c_uint32), _Cookie
    x.xcb_get_property.argtypes = (c_void_p, c_uint8, *(c_uint32,) * 5)
    x.xcb_intern_atom.restype = x.xcb_get_property.restype = _Cookie
    for reply in (x.xcb_intern_atom_reply, x.xcb_get_property_reply, x.xcb_get_selection_owner_reply):
        reply.argtypes, reply.restype = (c_void_p, _Cookie, c_void_p), c_void_p
    x.xcb_get_property_value.argtypes, x.xcb_get_property_value.restype = (c_void_p,), c_void_p
    x.xcb_get_property_value_length.argtypes = (c_void_p,)
    return x


class X11Front:
    """Implements the ``WindowInFront`` port."""

    def __init__(self) -> None:
        self._x, self._c = _library(), ctypes.CDLL("libc.so.6")
        self._c.free.argtypes = (c_void_p,)
        self._connection: Any = self._x.xcb_connect(None, None)
        if self._x.xcb_connection_has_error(self._connection):
            self.close()
            raise OSError("No X server")
        screens = self._x.xcb_setup_roots_iterator(self._x.xcb_get_setup(self._connection))
        self._root = int(screens.data[0])
        self._atoms: dict[str, int] = {}

    def close(self) -> None:
        if self._connection:
            self._x.xcb_disconnect(self._connection)
            self._connection = None

    def look(self) -> FrontWindow | None:
        window = self._numbers(self._root, "_NET_ACTIVE_WINDOW")
        if not window or not window[0]:
            return None
        title = self._bytes(window[0], "_NET_WM_NAME").decode("utf-8", "replace")
        full = self._atom("_NET_WM_STATE_FULLSCREEN") in self._numbers(window[0], "_NET_WM_STATE")
        return FrontWindow(self._program(window[0]), title, full)

    @property
    def see_through(self) -> bool:
        cookie = self._x.xcb_get_selection_owner(self._connection, self._atom("_NET_WM_CM_S0"))
        reply = self._x.xcb_get_selection_owner_reply(self._connection, cookie, None)
        owner = _Answer.from_address(reply).value if reply else 0
        self._c.free(reply)
        return bool(owner)

    def _program(self, window: int) -> str:
        process = self._numbers(window, "_NET_WM_PID")
        try:
            return Path(f"/proc/{process[0]}/comm").read_text().strip()
        except (IndexError, OSError):  # of another computer, or in a container that hides it
            name = self._bytes(window, "WM_CLASS").split(b"\0")[0]
            return name.decode("latin-1")

    def _atom(self, name: str) -> int:
        if name not in self._atoms:
            cookie = self._x.xcb_intern_atom(self._connection, 0, len(name), name.encode())
            reply = self._x.xcb_intern_atom_reply(self._connection, cookie, None)
            if not reply:
                return 0
            self._atoms[name] = _Answer.from_address(reply).value
            self._c.free(reply)
        return self._atoms[name]

    def _bytes(self, window: int, name: str) -> bytes:
        cookie = self._x.xcb_get_property(self._connection, 0, window, self._atom(name), _ANY, 0, _LONGS)
        reply = self._x.xcb_get_property_reply(self._connection, cookie, None)
        if not reply:
            return b""
        length = self._x.xcb_get_property_value_length(reply)
        value = ctypes.string_at(self._x.xcb_get_property_value(reply), length)
        self._c.free(reply)
        return value

    def _numbers(self, window: int, name: str) -> list[int]:
        value = self._bytes(window, name)
        return memoryview(value[: len(value) // 4 * 4]).cast("I").tolist()
