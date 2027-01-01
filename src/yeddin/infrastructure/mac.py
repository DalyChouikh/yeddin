"""Mouse, keys and the global shortcut on a Mac, through Apple's own C and Objective-C libraries (ctypes, no third-party
dependency).

- macOS lets a program post mouse events only once the user has allowed it, under Privacy & Security, Accessibility.
- A Mac expects each click to say whether it is the first, second or third of a row; nothing works that out for it.
- Volume and track keys aren't keys of the keyboard here but events of their own, which only AppKit can build.
"""

from __future__ import annotations

import sys

if sys.platform != "darwin":
    raise ImportError("Quartz only exists on a Mac")

import ctypes
import logging
import subprocess
import time
from collections.abc import Callable, Mapping
from ctypes import (
    CDLL,
    CFUNCTYPE,
    POINTER,
    byref,
    c_bool,
    c_double,
    c_int32,
    c_int64,
    c_long,
    c_short,
    c_uint32,
    c_void_p,
)
from enum import IntEnum, StrEnum
from functools import cache
from typing import Any

from yeddin.domain.ports import ControlNotAllowedError, EditKey, MouseButton, SystemKey
from yeddin.infrastructure.display import Display, around

log = logging.getLogger(__name__)

BUNDLE = "io.github.dalychouikh.yeddin"  # as in installer/yeddin.spec
_FRAMEWORKS = "/System/Library/Frameworks/{0}.framework/{0}"
_ASK = "macOS asks for your permission before an app may move the mouse. Allow Yeddin under Accessibility."
_THEN = "Switch on Yeddin in the list, and it starts."
_SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"

# CGEventTypes.h
_MOVED = 5
_DOWN = {MouseButton.LEFT: 1, MouseButton.RIGHT: 3}
_UP = {MouseButton.LEFT: 2, MouseButton.RIGHT: 4}
_DRAGGED = {MouseButton.LEFT: 6, MouseButton.RIGHT: 7}
_NUMBER = {MouseButton.LEFT: 0, MouseButton.RIGHT: 1}
_HID_TAP = 0
_CLICK_STATE, _USER_DATA = 1, 42  # event fields
_PIXELS = 0  # a scroll unit
YEDDIN_TAG = 0x59454444  # "YEDD", so Yeddin's own events can be told apart

#: A notch of the wheel is 120 units, and about 100 pixels in a browser.
PIXELS_PER_UNIT = 100 / 120
#: A pinch on the trackpad. Apple has no public way to build one, so these are the numbers that its own events have:
#: the kind of event, its fields for the kind of gesture, how far it has come and how much it zooms.
_KIND_FIELD, _GESTURE = 55, 29
_GESTURE_FIELD, _ZOOM = 110, 8
_PHASE_FIELD, _BEGAN, _CHANGED, _ENDED = 132, 1, 2, 4
_MAGNIFICATION_FIELD = 113
#: What a notch of the wheel zooms: five of them double the size, as in a browser's steps from 100 to 200%.
NOTCHES_TO_DOUBLE = 5
#: Another press this soon and this near, in points, is part of the same double or triple click.
DOUBLE_CLICK_S, DOUBLE_CLICK_NEAR = 0.5, 5.0

#: Virtual key codes (Events.h) and media keys (ev_keymap.h).
_PLAIN_KEYS = {
    SystemKey.PREVIOUS_PAGE: 0x74, SystemKey.NEXT_PAGE: 0x79, SystemKey.BACK: 0x7B, SystemKey.FORWARD: 0x7C,
}  # fmt: skip
_EDIT_KEYS = {EditKey.BACKSPACE: 0x33, EditKey.ENTER: 0x24, EditKey.LEFT: 0x7B, EditKey.RIGHT: 0x7C}
_ON_SCREEN = 1 | 1 << 4  # kCGWindowListOptionOnScreenOnly, kCGWindowListExcludeDesktopElements
_NON_ACTIVATING = 1 << 7  # NSWindowStyleMaskNonactivatingPanel
_MEDIA_KEYS = {
    SystemKey.VOLUME_UP: 0,
    SystemKey.VOLUME_DOWN: 1,
    SystemKey.MUTE: 7,
    SystemKey.PLAY_PAUSE: 16,
    SystemKey.NEXT_TRACK: 17,
    SystemKey.PREVIOUS_TRACK: 18,
}
_SYSTEM_DEFINED, _MEDIA_SUBTYPE = 14, 8
_KEY_DOWN, _KEY_UP = 0xA, 0xB

#: Where the letters are on the keyboard, whatever is printed on them (Events.h, kVK_ANSI_*).
_KEY_CODES = {
    **dict(zip("ASDFHGZXCV", range(10), strict=True)),
    **{"B": 11, "Q": 12, "W": 13, "E": 14, "R": 15, "Y": 16, "T": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22},
    **{"5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "O": 31, "U": 32, "I": 34, "P": 35, "L": 37, "J": 38, "K": 40},
    **{"N": 45, "M": 46, "F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96, "F6": 97, "F7": 98, "F8": 100},
    **{"F9": 101, "F10": 109, "F11": 103, "F12": 111},
}
_MODIFIERS = {"win": 0x100, "shift": 0x200, "alt": 0x800, "ctrl": 0x1000}  # "win" is the Command key
_KEYBOARD_CLASS, _HOTKEY_PRESSED = int.from_bytes(b"keyb"), 5


class CGPoint(ctypes.Structure):
    _fields_ = (("x", c_double), ("y", c_double))


class CGRect(ctypes.Structure):
    _fields_ = (("x", c_double), ("y", c_double), ("width", c_double), ("height", c_double))


class _EventType(ctypes.Structure):
    _fields_ = (("kind_class", c_uint32), ("kind", c_uint32))


class _HotkeyId(ctypes.Structure):
    _fields_ = (("signature", c_uint32), ("id", c_uint32))


@cache
def _quartz() -> CDLL:
    q = CDLL(_FRAMEWORKS.format("ApplicationServices"))
    q.CGEventCreate.argtypes, q.CGEventCreate.restype = (c_void_p,), c_void_p
    q.CGEventGetLocation.argtypes, q.CGEventGetLocation.restype = (c_void_p,), CGPoint
    q.CGEventCreateMouseEvent.argtypes = (c_void_p, c_uint32, CGPoint, c_uint32)
    q.CGEventCreateMouseEvent.restype = c_void_p
    q.CGEventCreateScrollWheelEvent2.argtypes = (c_void_p, c_uint32, c_uint32, c_int32, c_int32, c_int32)
    q.CGEventCreateScrollWheelEvent2.restype = c_void_p
    q.CGEventCreateKeyboardEvent.argtypes = (c_void_p, ctypes.c_uint16, c_bool)
    q.CGEventCreateKeyboardEvent.restype = c_void_p
    q.CGEventKeyboardSetUnicodeString.argtypes = (c_void_p, ctypes.c_ulong, c_void_p)
    q.CGEventKeyboardSetUnicodeString.restype = None
    q.CGWindowListCopyWindowInfo.argtypes = (ctypes.c_uint32, ctypes.c_uint32)
    q.CGWindowListCopyWindowInfo.restype = c_void_p
    q.CGEventSetFlags.argtypes, q.CGEventSetFlags.restype = (c_void_p, ctypes.c_uint64), None
    q.CGEventSetIntegerValueField.argtypes = (c_void_p, c_uint32, c_int64)
    q.CGEventSetDoubleValueField.argtypes = (c_void_p, c_uint32, c_double)
    q.CGEventSetDoubleValueField.restype = None
    q.CGEventPost.argtypes = (c_uint32, c_void_p)
    q.CGEventPost.restype = None
    q.CFRelease.argtypes, q.CFRelease.restype = (c_void_p,), None
    q.CGGetActiveDisplayList.argtypes = (c_uint32, POINTER(c_uint32), POINTER(c_uint32))
    q.CGDisplayBounds.argtypes, q.CGDisplayBounds.restype = (c_uint32,), CGRect
    q.CGPreflightPostEventAccess.restype = c_bool
    q.AXIsProcessTrusted.restype = q.AXIsProcessTrustedWithOptions.restype = ctypes.c_ubyte
    q.AXIsProcessTrustedWithOptions.argtypes = (c_void_p,)
    return q


# ----------------------------------------------------------------------------------------------- Objective-C
@cache
def _objc() -> CDLL:
    CDLL(_FRAMEWORKS.format("AppKit"))
    lib = CDLL("/usr/lib/libobjc.A.dylib")
    lib.objc_getClass.argtypes, lib.objc_getClass.restype = (ctypes.c_char_p,), c_void_p
    lib.sel_registerName.argtypes, lib.sel_registerName.restype = (ctypes.c_char_p,), c_void_p
    lib.objc_autoreleasePoolPush.restype = c_void_p
    lib.objc_autoreleasePoolPop.argtypes = (c_void_p,)
    return lib


def send(target: int | None, message: str, *args: Any, types: tuple[Any, ...] = (), returns: Any = c_void_p) -> Any:
    """``[target message: args]``. ``types`` are those of the arguments."""
    lib = _objc()
    call = ctypes.cast(lib.objc_msgSend, CFUNCTYPE(returns, c_void_p, c_void_p, *types))
    return call(target, lib.sel_registerName(message.encode()), *args)


def cocoa_class(name: str) -> int:
    return int(_objc().objc_getClass(name.encode()))


def _string(text: str) -> int:
    return int(
        send(cocoa_class("NSString"), "stringWithUTF8String:", text.encode(), types=(ctypes.c_char_p,))  # autoreleased
    )


@cache
def stay_awake() -> None:
    """Keep macOS from slowing the app down when its window isn't in front, which is when Yeddin is used."""
    pool = _objc().objc_autoreleasePoolPush()
    options = 0x00FFFFFF & ~(1 << 20) | 0xFF00000000  # user-initiated, latency-critical; the Mac itself may sleep
    info = send(cocoa_class("NSProcessInfo"), "processInfo")
    activity = send(
        info,
        "beginActivityWithOptions:reason:",
        options,
        _string("Following the hand"),
        types=(ctypes.c_uint64, c_void_p),
    )
    send(activity, "retain")  # for as long as the app runs
    _objc().objc_autoreleasePoolPop(pool)


def languages() -> list[str]:
    """What the user reads, the preferred one first, like "fr-TN". Unlike Qt's list, this one knows that a language can
    be set for one app alone."""
    pool = _objc().objc_autoreleasePoolPush()
    wanted = send(cocoa_class("NSLocale"), "preferredLanguages")
    each = (send(wanted, "objectAtIndex:", i, types=(c_long,)) for i in range(send(wanted, "count", returns=c_long)))
    codes = [(send(one, "UTF8String", returns=ctypes.c_char_p) or b"").decode() for one in each]
    _objc().objc_autoreleasePoolPop(pool)
    return codes


_menu: dict[int, str] = {}  # the lines of the app's own menu, as they were called first


def name_menu(said: Mapping[str, str]) -> list[str]:
    """Give the lines of the app's own menu, which Qt writes in English, the names in ``said``."""
    names = []
    pool = _objc().objc_autoreleasePoolPush()
    menu = send(send(cocoa_class("NSApplication"), "sharedApplication"), "mainMenu")
    if menu and send(menu, "numberOfItems", returns=c_long):
        menu = send(send(menu, "itemAtIndex:", 0, types=(c_long,)), "submenu")
        for i in range(send(menu, "numberOfItems", returns=c_long) if menu else 0):
            item = send(menu, "itemAtIndex:", i, types=(c_long,))
            if item not in _menu:
                title = send(send(item, "title"), "UTF8String", returns=ctypes.c_char_p) or b""
                _menu[item] = title.decode()
            if name := said.get(_menu[item]):
                send(item, "setTitle:", _string(name), types=(c_void_p,))
                names.append(name)
    _objc().objc_autoreleasePoolPop(pool)
    return names


# ------------------------------------------------------------------------------------------------ permission
def may_control() -> bool:
    q = _quartz()
    return bool(q.AXIsProcessTrusted() or q.CGPreflightPostEventAccess())


def ask_for_control() -> bool:
    """Show macOS's question, which leads to the list with the switch. The user answers there, so this returns True
    only if that is done already.

    Yeddin isn't signed with a paid certificate, so macOS takes every new version for another app, while its list
    still shows the last one, switched on and without effect. That entry has to go first.
    """
    if may_control():  # switched on since we last looked: what follows would take it back
        return True
    if getattr(sys, "frozen", False):
        for service in ("Accessibility", "PostEvent"):
            command = ["/usr/bin/tccutil", "reset", service, BUNDLE]
            done = subprocess.run(command, check=False, capture_output=True, text=True)  # noqa: S603 - fixed text
            log.info("%s", (done.stdout + done.stderr).strip())
    else:  # the terminal's entry stays, and macOS asks only once
        subprocess.run(["/usr/bin/open", _SETTINGS], check=False)  # noqa: S603 - fixed text
    # This puts Yeddin in the list. CGRequestPostEventAccess doesn't, though its question looks the same.
    pool = _objc().objc_autoreleasePoolPush()
    yes = send(cocoa_class("NSNumber"), "numberWithBool:", True, types=(c_bool,))
    prompt = c_void_p.in_dll(_quartz(), "kAXTrustedCheckOptionPrompt").value
    options = send(cocoa_class("NSDictionary"), "dictionaryWithObject:forKey:", yes, prompt, types=(c_void_p, c_void_p))
    _quartz().AXIsProcessTrustedWithOptions(options)
    _objc().objc_autoreleasePoolPop(pool)
    return may_control()


class Access(IntEnum):  # AVAuthorizationStatus
    NOT_ASKED = 0
    RESTRICTED = 1
    DENIED = 2
    ALLOWED = 3


class _BlockSize(ctypes.Structure):
    _fields_ = (("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong))


class _Block(ctypes.Structure):
    """An Objective-C block that holds nothing but a function."""

    _fields_ = (
        ("isa", c_void_p),
        ("flags", ctypes.c_int),
        ("reserved", ctypes.c_int),
        ("invoke", c_void_p),
        ("descriptor", POINTER(_BlockSize)),
    )


_Answer = CFUNCTYPE(None, c_void_p, c_bool)
_kept: list[object] = []  # what macOS will still call


class Device(StrEnum):
    CAMERA = "AVMediaTypeVideo"
    MICROPHONE = "AVMediaTypeAudio"


def _capture_device(which: Device) -> tuple[int, int]:
    """The class that knows about cameras and microphones, and its word for one of them."""
    _objc()
    av = CDLL(_FRAMEWORKS.format("AVFoundation"))
    return cocoa_class("AVCaptureDevice"), int(c_void_p.in_dll(av, which.value).value or 0)


def access_to(which: Device) -> Access:
    device, kind = _capture_device(which)
    return Access(send(device, "authorizationStatusForMediaType:", kind, types=(c_void_p,), returns=c_long))


def ask_for(which: Device, answered: Callable[[bool], None]) -> None:
    """Show macOS's question. ``answered`` is called on a thread of the system. The app must say in its Info.plist why
    it wants the device, or macOS ends it on the spot."""
    device, kind = _capture_device(which)
    answer = _Answer(lambda _, granted: answered(bool(granted)))
    size = _BlockSize(0, ctypes.sizeof(_Block))
    isa = ctypes.addressof(c_void_p.in_dll(CDLL(None), "_NSConcreteGlobalBlock"))
    block = _Block(isa, 1 << 28, 0, ctypes.cast(answer, c_void_p), ctypes.pointer(size))  # BLOCK_IS_GLOBAL
    _kept.extend((answer, size, block))
    message = "requestAccessForMediaType:completionHandler:"
    send(device, message, kind, ctypes.addressof(block), types=(c_void_p, c_void_p), returns=None)


# ---------------------------------------------------------------------------------------------- mouse and keys
def _post(event: int | None, fields: dict[int, int] | None = None) -> None:
    if not event:
        log.debug("Quartz made no event")
        return
    q = _quartz()
    for field, value in {_USER_DATA: YEDDIN_TAG, **(fields or {})}.items():
        q.CGEventSetIntegerValueField(event, field, value)
    q.CGEventPost(_HID_TAP, event)
    q.CFRelease(event)


def cursor() -> tuple[float, float]:
    q = _quartz()
    event = q.CGEventCreate(None)
    at = q.CGEventGetLocation(event)
    q.CFRelease(event)
    return at.x, at.y


def display_under_cursor() -> Display:
    q = _quartz()
    ids, count = (c_uint32 * 16)(), c_uint32()
    q.CGGetActiveDisplayList(16, ids, byref(count))
    bounds = [q.CGDisplayBounds(i) for i in ids[: count.value]]
    if not bounds:
        raise OSError("The Mac names no display")
    return around([(int(b.x), int(b.y), int(b.width), int(b.height)) for b in bounds], cursor())


class Clicks:
    """Which click of a row a press is: 1, 2 for a double click, 3 for a triple one."""

    def __init__(self) -> None:
        self._last: tuple[MouseButton, float, float, float] | None = None
        self.count = 1

    def press(self, button: MouseButton, x: float, y: float, now: float) -> int:
        again = (
            self._last is not None
            and self._last[0] is button
            and now - self._last[1] <= DOUBLE_CLICK_S
            and max(abs(x - self._last[2]), abs(y - self._last[3])) <= DOUBLE_CLICK_NEAR
        )
        self.count = self.count % 3 + 1 if again else 1
        self._last = (button, now, x, y)
        return self.count


class QuartzPointer:
    """Implements the ``PointerOutput`` port on a Mac."""

    def __init__(self) -> None:
        if not may_control():
            raise ControlNotAllowedError(_ASK, ask_for_control, _THEN, may_control)
        stay_awake()
        self._display = display_under_cursor()
        self._at = CGPoint(*cursor())
        self._held: MouseButton | None = None
        self._clicks = Clicks()
        self._rest = 0.0
        self._zooming = False
        log.info("Driving the display %s", self._display)

    @property
    def aspect(self) -> float:
        return self._display.aspect

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        self._at = CGPoint(*self._display.point(x, y))
        if self._held is None:
            self._mouse(_MOVED, MouseButton.LEFT, {})
        else:
            self._mouse(_DRAGGED[self._held], self._held, {_CLICK_STATE: self._clicks.count})

    def press(self, button: MouseButton) -> None:
        count = self._clicks.press(button, self._at.x, self._at.y, time.monotonic())
        self._held = button
        self._mouse(_DOWN[button], button, {_CLICK_STATE: count})

    def release(self, button: MouseButton) -> None:
        self._held = None
        self._mouse(_UP[button], button, {_CLICK_STATE: self._clicks.count})

    def scroll(self, units: int) -> None:
        self._rest += units * PIXELS_PER_UNIT
        pixels = int(self._rest)
        self._rest -= pixels
        if pixels:
            _post(_quartz().CGEventCreateScrollWheelEvent2(None, _PIXELS, 1, pixels, 0, 0))

    def zoom(self, units: int) -> None:
        """As two fingers on the trackpad do, which programs on a Mac know, and Ctrl with the wheel they don't."""
        if not self._zooming:
            self._zooming = True
            self._pinch(_BEGAN, 0.0)
        self._pinch(_CHANGED, 2 ** (units / 120 / NOTCHES_TO_DOUBLE) - 1)

    def end_zoom(self) -> None:
        if self._zooming:
            self._zooming = False
            self._pinch(_ENDED, 0.0)

    def close(self) -> None:
        self.end_zoom()

    def _pinch(self, phase: int, magnification: float) -> None:
        q = _quartz()
        event = q.CGEventCreate(None)
        # In this order: before it is a gesture, and a zoom, an event has no room for how much it zooms.
        for field, value in ((_KIND_FIELD, _GESTURE), (_GESTURE_FIELD, _ZOOM), (_PHASE_FIELD, phase)):
            q.CGEventSetIntegerValueField(event, field, value)
        q.CGEventSetDoubleValueField(event, _MAGNIFICATION_FIELD, magnification)
        _post(event)

    def _mouse(self, kind: int, button: MouseButton, fields: dict[int, int]) -> None:
        _post(_quartz().CGEventCreateMouseEvent(None, kind, self._at, _NUMBER[button]), fields)


class QuartzKeys:
    """Implements the ``KeyOutput`` port on a Mac."""

    def tap(self, key: SystemKey) -> None:
        if key in _PLAIN_KEYS:
            for down in (True, False):
                _post(_quartz().CGEventCreateKeyboardEvent(None, _PLAIN_KEYS[key], down))
            return
        pool = _objc().objc_autoreleasePoolPush()
        for state in (_KEY_DOWN, _KEY_UP):
            event = send(
                cocoa_class("NSEvent"),
                "otherEventWithType:location:modifierFlags:timestamp:windowNumber:context:subtype:data1:data2:",
                _SYSTEM_DEFINED, CGPoint(0, 0), state << 8, 0.0, 0, None, _MEDIA_SUBTYPE,
                _MEDIA_KEYS[key] << 16 | state << 8, -1,
                types=(ctypes.c_ulong, CGPoint, ctypes.c_ulong, c_double, c_long, c_void_p, c_short, c_long, c_long),
            )  # fmt: skip
            _quartz().CGEventPost(_HID_TAP, send(event, "CGEvent"))  # the NSEvent owns it
        _objc().objc_autoreleasePoolPop(pool)


class QuartzText:
    """Implements the ``TextOutput`` port on a Mac: characters as they are, whatever the keyboard's layout."""

    def type(self, text: str) -> None:
        for char in text:
            units = char.encode("utf-16-le")
            for down in (True, False):
                event = _quartz().CGEventCreateKeyboardEvent(None, 0, down)
                _quartz().CGEventSetFlags(event, 0)  # a Command key held meanwhile would make it a shortcut
                _quartz().CGEventKeyboardSetUnicodeString(event, len(units) // 2, units)
                _post(event)

    def tap(self, key: EditKey) -> None:
        for down in (True, False):
            _post(_quartz().CGEventCreateKeyboardEvent(None, _EDIT_KEYS[key], down))

    def close(self) -> None:
        """Nothing to give back."""


# --------------------------------------------------------------------------------------------------- shortcut
_Handler = CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)


class MacHotkey:
    """Calls ``callback``, on the main thread, whenever the keys are pressed in any program. Needs no permission."""

    def __init__(self, modifiers: frozenset[str], key: str, callback: Callable[[], None]) -> None:
        self._code, self._modifiers = _KEY_CODES[key], sum(_MODIFIERS[m] for m in modifiers)

        def pressed(*_: object) -> int:
            callback()
            return 0

        self._handler = _Handler(pressed)  # kept: the system holds only its address
        self._key, self._installed = c_void_p(), c_void_p()
        c = self._carbon = CDLL(_FRAMEWORKS.format("Carbon"))
        c.GetApplicationEventTarget.restype = c_void_p
        c.InstallEventHandler.argtypes = (
            c_void_p, _Handler, ctypes.c_ulong, POINTER(_EventType), c_void_p, POINTER(c_void_p),
        )  # fmt: skip
        c.RegisterEventHotKey.argtypes = (c_uint32, c_uint32, _HotkeyId, c_void_p, c_uint32, POINTER(c_void_p))
        c.UnregisterEventHotKey.argtypes = c.RemoveEventHandler.argtypes = (c_void_p,)

    def start(self) -> bool:
        target = self._carbon.GetApplicationEventTarget()
        kind = _EventType(_KEYBOARD_CLASS, _HOTKEY_PRESSED)
        if self._carbon.InstallEventHandler(target, self._handler, 1, byref(kind), None, byref(self._installed)):
            return False
        name = _HotkeyId(YEDDIN_TAG, 1)
        if self._carbon.RegisterEventHotKey(self._code, self._modifiers, name, target, 0, byref(self._key)):
            self.stop()
            return False
        return True

    def stop(self) -> None:
        if self._key:
            self._carbon.UnregisterEventHotKey(self._key)
        if self._installed:
            self._carbon.RemoveEventHandler(self._installed)
        self._key, self._installed = c_void_p(), c_void_p()


# ---------------------------------------------------------------------------------------------------- windows
_ABOVE_THE_MENU_BAR = 25  # NSStatusWindowLevel
#: On every space, not moved by Mission Control, left out of Command-Tab's windows, and over full-screen apps too.
_EVERYWHERE = 1 << 0 | 1 << 4 | 1 << 6 | 1 << 8


def float_everywhere(view: int) -> None:
    """Keep the window of this NSView above everything, also while another app is in front or fills the screen."""
    window = send(view, "window")
    if window:
        send(window, "setLevel:", _ABOVE_THE_MENU_BAR, types=(c_long,), returns=None)
        send(window, "setCollectionBehavior:", _EVERYWHERE, types=(ctypes.c_ulong,), returns=None)
        send(window, "setHidesOnDeactivate:", False, types=(c_bool,), returns=None)


def app_in_front() -> int:
    """The process whose window is above all others, or 0. AppKit knows too, but tells it only to a main thread."""
    pool = _objc().objc_autoreleasePoolPush()
    windows = _quartz().CGWindowListCopyWindowInfo(_ON_SCREEN, 0)
    try:
        for i in range(send(windows, "count", returns=ctypes.c_ulong) if windows else 0):
            window = send(windows, "objectAtIndex:", i, types=(ctypes.c_ulong,))
            layer, owner = (
                send(send(window, "objectForKey:", _string(key), types=(c_void_p,)), "intValue", returns=ctypes.c_int)
                for key in ("kCGWindowLayer", "kCGWindowOwnerPID")
            )
            if layer == 0:  # not the menu bar, nor the Dock, nor Yeddin's own keyboard
                return int(owner)
        return 0
    finally:
        if windows:
            _quartz().CFRelease(windows)
        _objc().objc_autoreleasePoolPop(pool)


def leave_the_keyboard(view: int) -> None:
    """A click on the window of this NSView leaves the app in front where it is, and with it the keyboard."""
    window = send(view, "window")
    if window:
        style = send(window, "styleMask", returns=ctypes.c_ulong)
        send(window, "setStyleMask:", style | _NON_ACTIVATING, types=(ctypes.c_ulong,), returns=None)
        # AppKit heeds the style only in a window that was made with it, and Qt makes its windows without. Only this
        # message, which Apple doesn't document, still changes it (Wine does the same).
        prevent = _objc().sel_registerName(b"_setPreventsActivation:")
        if send(window, "respondsToSelector:", prevent, types=(c_void_p,), returns=c_bool):
            send(window, "_setPreventsActivation:", True, types=(c_bool,), returns=None)
        else:
            log.info("The keyboard can't leave the app in front active")
