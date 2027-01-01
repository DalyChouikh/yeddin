"""Mouse, keys and the global shortcut on an X11 desktop, through Xlib and its XTEST extension (ctypes, no third-party
dependency).

XTEST events look to every program like those of a real mouse. The wheel only turns by whole notches here: a notch is
a press of button 4 or 5.
"""

from __future__ import annotations

import sys

if sys.platform != "linux":
    raise ImportError("X11 is only used on Linux")

import ctypes
import logging
import os
import select
import threading
import time
from collections.abc import Callable
from ctypes import CFUNCTYPE, POINTER, byref, c_char_p, c_int, c_uint, c_ulong, c_void_p
from dataclasses import dataclass
from typing import Any

from yeddin.domain.ports import EditKey, MouseButton, NotInLayoutError, SystemKey
from yeddin.infrastructure.display import Display, around
from yeddin.infrastructure.wheel import Wheel

log = logging.getLogger(__name__)

_BUTTONS = {MouseButton.LEFT: 1, MouseButton.RIGHT: 3}
_WHEEL_UP, _WHEEL_DOWN = 4, 5
#: Keysyms (X11/keysymdef.h, X11/XF86keysym.h).
_KEYSYMS = {
    SystemKey.VOLUME_DOWN: 0x1008FF11,
    SystemKey.VOLUME_UP: 0x1008FF13,
    SystemKey.MUTE: 0x1008FF12,
    SystemKey.PLAY_PAUSE: 0x1008FF14,
    SystemKey.PREVIOUS_TRACK: 0x1008FF16,
    SystemKey.NEXT_TRACK: 0x1008FF17,
    SystemKey.PREVIOUS_PAGE: 0xFF55,
    SystemKey.NEXT_PAGE: 0xFF56,
    SystemKey.FORWARD: 0xFF53,
    SystemKey.BACK: 0xFF51,
}
_EDIT_KEYSYMS = {EditKey.BACKSPACE: 0xFF08, EditKey.ENTER: 0xFF0D, EditKey.LEFT: 0xFF51, EditKey.RIGHT: 0xFF53}
_SHIFT_L, _LEVEL3 = 0xFFE1, 0xFE03  # the keys for a layout's second and third characters
_CONTROL_L = 0xFFE3
_LATIN_9 = {0x13BC: "Œ", 0x13BD: "œ", 0x13BE: "Ÿ", 0x20AC: "€"}
_MODIFIERS = {"shift": 1 << 0, "ctrl": 1 << 2, "alt": 1 << 3, "win": 1 << 6}
_CAPS_LOCK, _NUM_LOCK = 1 << 1, 1 << 4
_CORE_KEYBOARD = 0x100
_KEY_PRESS = 2


class _MonitorInfo(ctypes.Structure):
    """XRRMonitorInfo."""

    _fields_ = (
        ("name", c_ulong),
        ("primary", c_int),
        ("automatic", c_int),
        ("noutput", c_int),
        ("x", c_int),
        ("y", c_int),
        ("width", c_int),
        ("height", c_int),
        ("mwidth", c_int),
        ("mheight", c_int),
        ("outputs", c_void_p),
    )


class _ErrorEvent(ctypes.Structure):
    """XErrorEvent."""

    _fields_ = (
        ("type", c_int),
        ("display", c_void_p),
        ("resourceid", c_ulong),
        ("serial", c_ulong),
        ("error_code", ctypes.c_ubyte),
        ("request_code", ctypes.c_ubyte),
        ("minor_code", ctypes.c_ubyte),
    )


class _XkbState(ctypes.Structure):
    """XkbStateRec."""

    _fields_ = (
        ("group", ctypes.c_ubyte),
        ("locked_group", ctypes.c_ubyte),
        ("base_group", ctypes.c_ushort),
        ("latched_group", ctypes.c_ushort),
        ("mods", ctypes.c_ubyte),
        ("base_mods", ctypes.c_ubyte),
        ("latched_mods", ctypes.c_ubyte),
        ("locked_mods", ctypes.c_ubyte),
        ("rest", ctypes.c_ubyte * 16),
    )


_ErrorHandler = CFUNCTYPE(c_int, c_void_p, POINTER(_ErrorEvent))


def _libraries() -> tuple[ctypes.CDLL, ctypes.CDLL, ctypes.CDLL]:
    x, test, randr = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6"), ctypes.CDLL("libXrandr.so.2")
    x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = (c_char_p,), c_void_p
    x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = (c_void_p,), c_ulong
    x.XKeysymToKeycode.argtypes, x.XKeysymToKeycode.restype = (c_void_p, c_ulong), ctypes.c_ubyte
    x.XQueryPointer.argtypes = (
        c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong), POINTER(c_int), POINTER(c_int), POINTER(c_int),
        POINTER(c_int), POINTER(c_uint),
    )  # fmt: skip
    x.XGrabKey.argtypes = (c_void_p, c_int, c_uint, c_ulong, c_int, c_int, c_int)
    x.XNextEvent.argtypes = (c_void_p, c_void_p)
    x.XSetErrorHandler.argtypes, x.XSetErrorHandler.restype = (c_void_p,), c_void_p
    x.XSync.argtypes = (c_void_p, c_int)
    x.XkbKeycodeToKeysym.argtypes = (c_void_p, ctypes.c_ubyte, c_int, c_int)
    x.XkbKeycodeToKeysym.restype = c_ulong
    x.XkbGetState.argtypes = (c_void_p, c_uint, POINTER(_XkbState))
    x.XkbLockModifiers.argtypes = (c_void_p, c_uint, c_uint, c_uint)
    x.XDisplayKeycodes.argtypes = (c_void_p, POINTER(c_int), POINTER(c_int))
    x.XChangeKeyboardMapping.argtypes = (c_void_p, c_int, c_int, POINTER(c_ulong), c_int)
    for name in ("XFlush", "XCloseDisplay", "XConnectionNumber", "XPending"):
        getattr(x, name).argtypes = (c_void_p,)
    test.XTestQueryExtension.argtypes = (c_void_p, *(POINTER(c_int),) * 4)
    test.XTestFakeMotionEvent.argtypes = (c_void_p, c_int, c_int, c_int, c_ulong)
    test.XTestFakeButtonEvent.argtypes = (c_void_p, c_uint, c_int, c_ulong)
    test.XTestFakeKeyEvent.argtypes = (c_void_p, c_uint, c_int, c_ulong)
    randr.XRRGetMonitors.argtypes = (c_void_p, c_ulong, c_int, POINTER(c_int))
    randr.XRRGetMonitors.restype = POINTER(_MonitorInfo)
    randr.XRRFreeMonitors.argtypes = (POINTER(_MonitorInfo),)
    x.XInitThreads()
    return x, test, randr


class Connection:
    """One connection to the X server. Use each from one thread at a time."""

    def __init__(self) -> None:
        self.x, self.test, self._randr = _libraries()
        self.display: Any = self.x.XOpenDisplay(None)
        if not self.display:
            raise OSError(f"No X server at DISPLAY={os.environ.get('DISPLAY', '')!r}")
        self.root = self.x.XDefaultRootWindow(self.display)

    def can_fake_input(self) -> bool:
        return bool(self.test.XTestQueryExtension(self.display, *(byref(c_int()) for _ in range(4))))

    def cursor(self) -> tuple[int, int]:
        x, y = c_int(), c_int()
        others = (byref(c_ulong()), byref(c_ulong()))
        self.x.XQueryPointer(
            self.display, self.root, *others, byref(x), byref(y), byref(c_int()), byref(c_int()), byref(c_uint())
        )
        return x.value, y.value

    def display_under_cursor(self) -> Display:
        count = c_int()
        monitors = self._randr.XRRGetMonitors(self.display, self.root, 1, byref(count))
        found = [(m.x, m.y, m.width, m.height) for m in monitors[: count.value]] if monitors else []
        if monitors:
            self._randr.XRRFreeMonitors(monitors)
        if not found:
            raise OSError("The X server names no display")
        return around(found, self.cursor())

    def keycode(self, keysym: int) -> int:
        return int(self.x.XKeysymToKeycode(self.display, keysym))

    def keycodes(self) -> tuple[int, int]:
        """The first keycode, and the one after the last."""
        first, last = c_int(), c_int()
        self.x.XDisplayKeycodes(self.display, byref(first), byref(last))
        return first.value, last.value + 1

    def flush(self) -> None:
        self.x.XFlush(self.display)

    def close(self) -> None:
        if self.display:
            self.x.XCloseDisplay(self.display)
            self.display = None


class XTestPointer:
    """Implements the ``PointerOutput`` port on X11."""

    def __init__(self) -> None:
        self._c = Connection()
        if not self._c.can_fake_input():
            raise OSError("The X server has no XTEST extension")
        self._display = self._c.display_under_cursor()
        self._wheel, self._zoom, self._ctrl = Wheel(), Wheel(), False
        log.info("Driving the display %s", self._display)

    @property
    def aspect(self) -> float:
        return self._display.aspect

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        if self._c.display:
            self._c.test.XTestFakeMotionEvent(self._c.display, -1, *self._display.pixel(x, y), 0)
            self._c.flush()

    def press(self, button: MouseButton) -> None:
        self._button(_BUTTONS[button], True)

    def release(self, button: MouseButton) -> None:
        self._button(_BUTTONS[button], False)

    def scroll(self, units: int) -> None:
        self._turn(self._wheel.notches(units))

    def zoom(self, units: int) -> None:
        if notches := self._zoom.notches(units):
            self._hold_ctrl(True)
            self._turn(notches)

    def end_zoom(self) -> None:
        self._zoom = Wheel()
        self._hold_ctrl(False)

    def close(self) -> None:
        self.end_zoom()
        self._c.close()

    def _turn(self, notches: int) -> None:
        for _ in range(abs(notches)):
            for down in (True, False):
                self._button(_WHEEL_UP if notches > 0 else _WHEEL_DOWN, down)

    def _hold_ctrl(self, down: bool) -> None:
        if down is not self._ctrl and self._c.display:
            self._ctrl = down
            self._c.test.XTestFakeKeyEvent(self._c.display, self._c.keycode(_CONTROL_L), down, 0)
            self._c.flush()

    def _button(self, button: int, down: bool) -> None:
        if self._c.display:
            self._c.test.XTestFakeButtonEvent(self._c.display, button, down, 0)
            self._c.flush()


class XTestKeys:
    """Implements the ``KeyOutput`` port on X11."""

    def __init__(self) -> None:
        self._c = Connection()

    def tap(self, key: SystemKey) -> None:
        code = self._c.keycode(_KEYSYMS[key])
        if not code:
            log.warning("This keyboard layout has no key for %s", key.value)
            return
        for down in (True, False):
            self._c.test.XTestFakeKeyEvent(self._c.display, code, down, 0)
        self._c.flush()

    def __del__(self) -> None:
        if hasattr(self, "_c"):
            self._c.close()


def char_of(keysym: int) -> str:
    """The character of a key's name (keysymdef.h), or "" if it isn't one."""
    if 0x20 <= keysym <= 0x7E or 0xA0 <= keysym <= 0xFF:
        return chr(keysym)
    if 0x5AC <= keysym <= 0x5F2:  # Arabic, from the time before Unicode
        return chr(keysym - 0x5A0 + 0x600)
    if 0x01000100 <= keysym <= 0x0110FFFF:
        return chr(keysym - 0x01000000)
    return _LATIN_9.get(keysym, "")


@dataclass(frozen=True, slots=True)
class Stroke:
    code: int  # the X keycode
    level: int = 0  # 1 with Shift, 2 with AltGr, 3 with both


def keymap(c: Connection) -> dict[str, Stroke]:
    """How to type each character of the layout in use."""
    state = _XkbState()
    c.x.XkbGetState(c.display, _CORE_KEYBOARD, byref(state))
    found: dict[str, Stroke] = {}
    for level in range(4):
        for code in range(*c.keycodes()):
            char = char_of(c.x.XkbKeycodeToKeysym(c.display, code, state.group, level))
            if char:
                found.setdefault(char, Stroke(code, level))
    return found


#: A program that is slow may read a letter so much later. Until then its key mustn't mean another one.
_READ_BY_S = 0.5


class XTestText:
    """Implements the ``TextOutput`` port on X11. Characters that the layout lacks are lent a key that nobody uses.

    A usual keyboard has 19 of them, and an Arabic sentence more letters. So two share a key, one of them with Shift.
    """

    def __init__(self) -> None:
        self._c = Connection()
        self._spare = [code for code in range(*self._c.keycodes()) if self._unused(code)]
        self._lent: dict[int, list[str]] = {}  # with the key used the longest ago first
        self._used: dict[int, float] = {}

    def type(self, text: str) -> None:
        self._c.x.XSync(self._c.display, 0)  # brings the news of another layout, if there is any
        self._lent = {code: chars for code, chars in self._lent.items() if self._still_means(code, chars[0])}
        known = {char: stroke for char, stroke in keymap(self._c).items() if stroke.code not in self._lent}
        # Together, as programs learn of a changed key only a moment later.
        changed = [self._lend(char) for char in dict.fromkeys(text) if char not in known and self._has_room(char)]
        if any(changed):
            time.sleep(0.03)
        caps = self._caps_lock()
        if caps:
            self._c.x.XkbLockModifiers(self._c.display, _CORE_KEYBOARD, _CAPS_LOCK, 0)
        for char in text:
            if char in known:
                self._press(known[char])
            elif self._spare:
                if self._lend(char):
                    time.sleep(0.03)
                self._press_lent(char)
        if caps:
            self._c.x.XkbLockModifiers(self._c.display, _CORE_KEYBOARD, _CAPS_LOCK, _CAPS_LOCK)
            self._c.flush()
        if not self._spare and not known.keys() >= set(text):
            raise NotInLayoutError

    def tap(self, key: EditKey) -> None:
        self._press(Stroke(self._c.keycode(_EDIT_KEYSYMS[key])))

    def _unused(self, code: int) -> bool:
        return not any(self._c.x.XkbKeycodeToKeysym(self._c.display, code, 0, level) for level in range(2))

    def _caps_lock(self) -> bool:
        state = _XkbState()
        self._c.x.XkbGetState(self._c.display, _CORE_KEYBOARD, byref(state))
        return bool(state.locked_mods & _CAPS_LOCK)

    def _still_means(self, code: int, char: str) -> bool:
        """Not if the user has chosen another layout since."""
        return char_of(self._c.x.XkbKeycodeToKeysym(self._c.display, code, 0, 0)) == char

    def _key_of(self, char: str) -> int | None:
        return next((code for code, chars in self._lent.items() if char in chars), None)

    def _half_free(self) -> int | None:
        return next((code for code, chars in self._lent.items() if len(chars) == 1), None)

    def _has_room(self, char: str) -> bool:
        return len(self._lent) < len(self._spare) or (self._key_of(char) or self._half_free()) is not None

    def _lend(self, char: str) -> bool:
        """Whether a key had to be changed for it."""
        if self._key_of(char) is not None:
            return False
        if (code := self._half_free()) is not None:
            self._lent[code].append(char)
        elif free := [code for code in self._spare if code not in self._lent]:
            code = free[0]
            self._lent[code] = [char]
        else:
            code = next(iter(self._lent))
            time.sleep(max(0.0, self._used.get(code, 0.0) + _READ_BY_S - time.monotonic()))
            del self._lent[code]
            self._lent[code] = [char]
        self._map(code, *(ord(c) if ord(c) < 0x100 else 0x01000000 + ord(c) for c in self._lent[code]))
        return True

    def _press_lent(self, char: str) -> None:
        code = self._key_of(char)
        if code is None:
            return
        chars = self._lent[code] = self._lent.pop(code)
        self._used[code] = time.monotonic()
        self._press(Stroke(code, chars.index(char)))

    def _map(self, code: int, *keysyms: int) -> None:
        """One letter alone is the same with and without Shift."""
        self._c.x.XChangeKeyboardMapping(self._c.display, code, 2, (c_ulong * 2)(keysyms[0], keysyms[-1]), 1)
        self._c.x.XSync(self._c.display, 0)

    def _press(self, stroke: Stroke) -> None:
        if not stroke.code or not self._c.display:
            return
        held = [self._c.keycode(k) for bit, k in ((1, _SHIFT_L), (2, _LEVEL3)) if stroke.level & bit]
        keys = [(code, True) for code in (*held, stroke.code)]
        keys += [(code, False) for code, _ in reversed(keys)]
        for code, down in keys:
            self._c.test.XTestFakeKeyEvent(self._c.display, code, down, 0)
        self._c.flush()

    def close(self) -> None:
        if self._c.display:
            for code in self._lent:
                self._map(code, 0)
            self._lent.clear()
        self._c.close()


class XHotkey:
    """Calls ``callback``, on a thread of its own, whenever the keys are pressed in any program."""

    def __init__(self, modifiers: frozenset[str], key: str, callback: Callable[[], None]) -> None:
        self._callback = callback
        self._modifiers = sum(_MODIFIERS[m] for m in modifiers)
        self._keysym = 0xFFBE + int(key[1:]) - 1 if len(key) > 1 else ord(key.lower())  # XK_F1, or Latin-1
        self._wake = os.pipe()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        """False if the keys can't be had, e.g. another program holds them."""
        try:
            c = Connection()
        except OSError as exc:
            log.warning("No global shortcut: %s", exc)
            return False
        refused: list[int] = []

        def note(_: int | None, event: Any) -> int:
            refused.append(event.contents.error_code)
            return 0

        handler = _ErrorHandler(note)
        before = c.x.XSetErrorHandler(ctypes.cast(handler, c_void_p))
        code = c.keycode(self._keysym)
        for lock in (0, _CAPS_LOCK, _NUM_LOCK, _CAPS_LOCK | _NUM_LOCK):  # they count as modifiers
            c.x.XGrabKey(c.display, code, self._modifiers | lock, c.root, 0, 1, 1)
        c.x.XSync(c.display, 0)
        c.x.XSetErrorHandler(before)
        if refused or not code:
            c.close()
            return False
        self._thread = threading.Thread(target=self._listen, args=(c,), name="yeddin-shortcut", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        if self._thread is not None:
            os.write(self._wake[1], b"x")
            self._thread.join(timeout=1.0)
            self._thread = None
        for end in self._wake:
            os.close(end)

    def _listen(self, c: Connection) -> None:
        event = ctypes.create_string_buffer(192)  # XEvent: 24 longs
        socket = c.x.XConnectionNumber(c.display)
        while True:
            while c.x.XPending(c.display):
                c.x.XNextEvent(c.display, event)
                if c_int.from_buffer(event).value == _KEY_PRESS:
                    self._callback()
            if self._wake[0] in select.select([socket, self._wake[0]], [], [])[0]:
                break
        c.close()
