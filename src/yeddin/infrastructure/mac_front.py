"""The window in front on a Mac. Where it is, the window server tells everybody; its title only Apple's accessibility
interface does, with the permission that Yeddin already has for the mouse."""

from __future__ import annotations

import sys

if sys.platform != "darwin":
    raise ImportError("this is how a Mac is asked")

import ctypes
import os
from ctypes import byref, c_bool, c_uint32, c_void_p

from yeddin.domain.ports import FrontWindow
from yeddin.infrastructure import mac
from yeddin.infrastructure.mac_fields import attribute, attribute_text, focused_window, release

_SHOWS = {"Keynote", "Microsoft PowerPoint"}  # their shows may lie in a layer above those of ordinary windows
_NOTCH = 0.93  # a window that fills the screen of a MacBook ends below its camera


class MacFront:
    """Implements the ``WindowInFront`` port."""

    see_through = True

    def close(self) -> None:
        """Nothing to give back."""

    def look(self) -> FrontWindow | None:
        front = _first_window()
        if front is None:
            return None
        process, program, place = front
        window = focused_window(process)
        if window is None:
            return FrontWindow(program, "", _fills(place, exactly=True))
        try:
            button = attribute(window, "AXCloseButton")
            if button is not None:
                release(button)
            full = attribute(window, "AXFullScreen")
            says_so = full is not None and bool(mac.send(full, "boolValue", returns=c_bool))
            if full is not None:
                release(full)
            filled = says_so or _fills(place, exactly=button is not None)
            return FrontWindow(program, attribute_text(window, "AXTitle"), filled, framed=button is not None)
        finally:
            release(window)


def _first_window() -> tuple[int, str, mac.CGRect] | None:
    """Of another program: its process, its name, and where the window is."""
    pool = mac._objc().objc_autoreleasePoolPush()
    windows = mac._quartz().CGWindowListCopyWindowInfo(mac._ON_SCREEN, 0)
    try:
        for i in range(mac.send(windows, "count", returns=ctypes.c_ulong) if windows else 0):
            window = mac.send(windows, "objectAtIndex:", i, types=(ctypes.c_ulong,))

            def said(key: str, of: int = window) -> int | None:
                value: int | None = mac.send(of, "objectForKey:", mac._string(key), types=(c_void_p,))
                return value

            layer, process = (
                int(mac.send(said(key), "intValue", returns=ctypes.c_int))
                for key in ("kCGWindowLayer", "kCGWindowOwnerPID")
            )
            name = mac.send(said("kCGWindowOwnerName"), "UTF8String", returns=ctypes.c_char_p) or b""
            program = name.decode("utf-8", "replace")
            if process == os.getpid() or (layer != 0 and program not in _SHOWS):
                continue
            place = mac.CGRect()
            _rectangle(said("kCGWindowBounds"), byref(place))
            if layer == 0 or _fills(place, exactly=False):
                return process, program, place
        return None
    finally:
        if windows:
            mac._quartz().CFRelease(windows)
        mac._objc().objc_autoreleasePoolPop(pool)


def _rectangle(dictionary: int | None, into: object) -> None:
    read = mac._quartz().CGRectMakeWithDictionaryRepresentation
    read.argtypes, read.restype = (c_void_p, c_void_p), c_bool
    read(dictionary, into)


def _fills(place: mac.CGRect, *, exactly: bool) -> bool:
    """Whether the window covers one of the displays."""
    q, count, ids = mac._quartz(), c_uint32(), (c_uint32 * 16)()
    q.CGGetActiveDisplayList(len(ids), ids, byref(count))
    least = 1.0 if exactly else _NOTCH
    left, top, width, height = place.x, place.y, place.width, place.height
    for display in ids[: count.value]:
        d = q.CGDisplayBounds(display)
        ends = abs(top + height - d.y - d.height) < 1
        if abs(left - d.x) < 1 and abs(width - d.width) < 1 and ends and height >= least * d.height - 1:
            return True
    return False
