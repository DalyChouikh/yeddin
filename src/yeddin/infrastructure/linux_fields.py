"""Whether the keyboard is in a text field, on Linux: asks AT-SPI, the desktops' accessibility service, as a screen
reader does (ctypes over libdbus, which every desktop has).

Programs tell AT-SPI where the keyboard goes; nobody can be asked for it. So this listens from the start, and reads
what has come in when it is asked. Programs only take part while somebody says that accessibility is wanted
(``IsEnabled``), which this does for as long as it is open.
"""

from __future__ import annotations

import sys

if sys.platform != "linux":
    raise ImportError("AT-SPI only exists on Linux")

import ctypes
import logging
from collections.abc import Callable
from ctypes import CDLL, POINTER, byref, c_char_p, c_int, c_uint, c_void_p
from functools import cache
from typing import Any

from yeddin.core.session import on_wayland
from yeddin.domain.ports import TextField
from yeddin.infrastructure.x11 import Connection

log = logging.getLogger(__name__)

_PATIENCE_MS = 1500
_SESSION = 0  # DBUS_BUS_SESSION
_STRING, _INT, _UINT, _BOOL, _VARIANT = (ord(c) for c in "siubv")
_CONTAINERS = frozenset(map(ord, "arv"))  # array, struct, variant
_ERROR = 3  # DBUS_MESSAGE_TYPE_ERROR
_REGISTRY = ("org.a11y.atspi.Registry", "/org/a11y/atspi/registry", "org.a11y.atspi.Registry")
_STATUS = ("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties")
_ACCESSIBLE, _COMPONENT = "org.a11y.atspi.Accessible", "org.a11y.atspi.Component"
_EVENT = "object:state-changed:focused"
_MATCH = "type='signal',interface='org.a11y.atspi.Event.Object',member='StateChanged',arg0='focused'"
_EDITABLE, _FOCUSED, _READ_ONLY = 1 << 7, 1 << 12, 1 << 43  # atspi-constants.h: AtspiStateType


class _Iter(ctypes.Structure):
    """DBusMessageIter, with room to spare."""

    _fields_ = (("_", c_void_p * 16),)


@cache
def _dbus() -> CDLL:
    d = CDLL("libdbus-1.so.3")
    for name, result, arguments in (
        ("dbus_threads_init_default", c_uint, ()),
        ("dbus_bus_get_private", c_void_p, (c_int, c_void_p)),
        ("dbus_connection_open_private", c_void_p, (c_char_p, c_void_p)),
        ("dbus_bus_register", c_uint, (c_void_p, c_void_p)),
        ("dbus_connection_set_exit_on_disconnect", None, (c_void_p, c_uint)),
        ("dbus_connection_get_is_connected", c_uint, (c_void_p,)),
        ("dbus_connection_close", None, (c_void_p,)),
        ("dbus_connection_unref", None, (c_void_p,)),
        ("dbus_bus_add_match", None, (c_void_p, c_char_p, c_void_p)),
        ("dbus_connection_read_write", c_uint, (c_void_p, c_int)),
        ("dbus_connection_flush", None, (c_void_p,)),
        ("dbus_connection_pop_message", c_void_p, (c_void_p,)),
        ("dbus_connection_send_with_reply_and_block", c_void_p, (c_void_p, c_void_p, c_int, c_void_p)),
        ("dbus_message_new_method_call", c_void_p, (c_char_p, c_char_p, c_char_p, c_char_p)),
        ("dbus_message_unref", None, (c_void_p,)),
        ("dbus_message_get_type", c_int, (c_void_p,)),
        ("dbus_message_get_sender", c_char_p, (c_void_p,)),
        ("dbus_message_get_path", c_char_p, (c_void_p,)),
        ("dbus_message_has_member", c_uint, (c_void_p, c_char_p)),
        ("dbus_message_iter_init", c_uint, (c_void_p, POINTER(_Iter))),
        ("dbus_message_iter_init_append", None, (c_void_p, POINTER(_Iter))),
        ("dbus_message_iter_append_basic", c_uint, (POINTER(_Iter), c_int, c_void_p)),
        ("dbus_message_iter_open_container", c_uint, (POINTER(_Iter), c_int, c_char_p, POINTER(_Iter))),
        ("dbus_message_iter_close_container", c_uint, (POINTER(_Iter), POINTER(_Iter))),
        ("dbus_message_iter_get_arg_type", c_int, (POINTER(_Iter),)),
        ("dbus_message_iter_get_basic", None, (POINTER(_Iter), c_void_p)),
        ("dbus_message_iter_recurse", None, (POINTER(_Iter), POINTER(_Iter))),
        ("dbus_message_iter_next", c_uint, (POINTER(_Iter),)),
    ):
        function = getattr(d, name)
        function.restype, function.argtypes = result, arguments
    d.dbus_threads_init_default()
    return d


def _append(at: _Iter, value: str | int | bool) -> None:
    d = _dbus()
    if isinstance(value, bool):  # the only truth value here is a property's, which goes into a variant
        inside = _Iter()
        d.dbus_message_iter_open_container(byref(at), _VARIANT, b"b", byref(inside))
        d.dbus_message_iter_append_basic(byref(inside), _BOOL, byref(c_uint(value)))
        d.dbus_message_iter_close_container(byref(at), byref(inside))
    elif isinstance(value, str):
        d.dbus_message_iter_append_basic(byref(at), _STRING, byref(c_char_p(value.encode())))
    else:
        d.dbus_message_iter_append_basic(byref(at), _UINT, byref(c_uint(value)))


def _values(at: _Iter) -> list[Any]:
    """The rest of a message or of a container in it: numbers, text, and lists of those."""
    d = _dbus()
    found: list[Any] = []
    while kind := d.dbus_message_iter_get_arg_type(byref(at)):
        if kind in _CONTAINERS:
            inside = _Iter()
            d.dbus_message_iter_recurse(byref(at), byref(inside))
            found.append(_values(inside))
        elif kind in (_INT, _UINT, _BOOL):
            number = c_int() if kind == _INT else c_uint()
            d.dbus_message_iter_get_basic(byref(at), byref(number))
            found.append(number.value)
        elif kind == _STRING:
            text = c_char_p()
            d.dbus_message_iter_get_basic(byref(at), byref(text))
            found.append((text.value or b"").decode())
        else:
            found.append(None)
        if not d.dbus_message_iter_next(byref(at)):
            break
    return found


def _contents(message: int) -> list[Any]:
    at = _Iter()
    return _values(at) if _dbus().dbus_message_iter_init(message, byref(at)) else []


class _Bus:
    def __init__(self, address: str | None = None) -> None:
        d = _dbus()
        if address is None:
            self._bus = d.dbus_bus_get_private(_SESSION, None)
        else:
            self._bus = d.dbus_connection_open_private(address.encode(), None)
            if self._bus and not d.dbus_bus_register(self._bus, None):
                d.dbus_connection_close(self._bus)
                d.dbus_connection_unref(self._bus)
                self._bus = None
        if not self._bus:
            raise OSError("The desktop has no accessibility service")
        d.dbus_connection_set_exit_on_disconnect(self._bus, 0)

    def ask(self, to: tuple[str, str, str], method: str, *arguments: str | int | bool) -> list[Any] | None:
        """The answer's values, or None if there was none."""
        d = _dbus()
        service, path, interface = to
        message = d.dbus_message_new_method_call(service.encode(), path.encode(), interface.encode(), method.encode())
        at = _Iter()
        d.dbus_message_iter_init_append(message, byref(at))
        for value in arguments:
            _append(at, value)
        answer = d.dbus_connection_send_with_reply_and_block(self._bus, message, _PATIENCE_MS, None)
        d.dbus_message_unref(message)
        if not answer:
            log.debug("No answer to %s", method)
            return None
        try:
            return None if d.dbus_message_get_type(answer) == _ERROR else _contents(answer)
        finally:
            d.dbus_message_unref(answer)

    def listen(self, match: str) -> None:
        _dbus().dbus_bus_add_match(self._bus, match.encode(), None)
        _dbus().dbus_connection_flush(self._bus)

    def heard(self, each: Callable[[str, str, list[Any]], None]) -> None:
        """Go through the signals that came in: sender, path, values."""
        d = _dbus()
        while d.dbus_connection_read_write(self._bus, 0):
            some = False
            while message := d.dbus_connection_pop_message(self._bus):
                some = True
                if d.dbus_message_has_member(message, b"StateChanged"):
                    sender, path = d.dbus_message_get_sender(message), d.dbus_message_get_path(message)
                    each((sender or b"").decode(), (path or b"").decode(), _contents(message))
                d.dbus_message_unref(message)
            if not some:
                return

    def close(self) -> None:
        _dbus().dbus_connection_close(self._bus)
        _dbus().dbus_connection_unref(self._bus)


class AtSpiFields:
    """Implements the ``TextFields`` port on Linux. Ask from the thread that made it."""

    def __init__(self) -> None:
        self._session = _Bus()
        self._switched_on = False
        address = self._session.ask(("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus"), "GetAddress")
        if not address:
            self._session.close()
            raise OSError("The desktop has no accessibility service")
        self._bus = _Bus(address[0])
        self._bus.listen(_MATCH)
        self._bus.ask(_REGISTRY, "RegisterEvent", _EVENT)
        wanted = self._session.ask(_STATUS, "Get", "org.a11y.Status", "IsEnabled")
        if wanted == [[0]]:
            self._switched_on = self._session.ask(_STATUS, "Set", "org.a11y.Status", "IsEnabled", True) is not None
        self._at: tuple[str, str] | None = None
        self._screen = Connection()

    def cursor(self) -> tuple[int, int]:
        return self._screen.cursor()

    def prepare(self) -> None:
        """Nothing to do: that somebody will ask was said to all programs at once."""

    def focused(self) -> TextField | None:
        self._bus.heard(self._on_focus)
        if self._at is None:
            return None
        service, path = self._at
        answer = self._bus.ask((service, path, _ACCESSIBLE), "GetState")
        if not answer or len(answer[0]) != 2:
            return None
        states = answer[0][0] | answer[0][1] << 32
        log.debug("The keyboard is in something with the states %#x", states)
        if states & (_EDITABLE | _FOCUSED | _READ_ONLY) != _EDITABLE | _FOCUSED:
            return None
        if on_wayland():
            return TextField()  # there, programs don't know where on the screen they are
        place = self._bus.ask((service, path, _COMPONENT), "GetExtents", 0)
        if not place:
            return TextField()
        x, y, width, height = place[0]
        return TextField(x, y, x + width, y + height)

    def _on_focus(self, sender: str, path: str, values: list[Any]) -> None:
        if len(values) > 1 and values[0] == "focused" and values[1]:
            self._at = sender, path

    def close(self) -> None:
        if self._switched_on:
            self._session.ask(_STATUS, "Set", "org.a11y.Status", "IsEnabled", False)
        self._bus.close()
        self._session.close()
        self._screen.close()
