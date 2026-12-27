"""Calling Windows' COM objects by their tables of functions (ctypes, no third-party dependency)."""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise ImportError("COM only exists on Windows")

import ctypes
import uuid
from ctypes import POINTER, c_long, c_void_p
from typing import Any

RELEASE = 2  # the place in every table
VT_I4, VT_BOOL = 3, 11


class Variant(ctypes.Structure):
    """VARIANT, for a number or a truth value."""

    _fields_ = (("kind", ctypes.c_ushort), ("_", ctypes.c_ushort * 3), ("number", c_long), ("rest", c_void_p * 2))


def guid(text: str) -> Any:
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def call(thing: c_void_p, place: int, types: tuple[Any, ...], *args: Any) -> int:
    """Call the function at ``place`` in a COM object's table. 0 is success."""
    table = ctypes.cast(thing, POINTER(POINTER(c_void_p))).contents
    return int(ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[place] or 0)(thing, *args))
