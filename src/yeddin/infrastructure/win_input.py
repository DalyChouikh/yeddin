"""Windows mouse and key output through the ``SendInput`` API (ctypes, no third-party dependency).

Absolute coordinates use the 0..65535 range over the whole virtual desktop (``MOUSEEVENTF_VIRTUALDESK``). This is
independent of display scaling (DPI), so the cursor lands in the same place at 100 %, 150 % or 200 %.
Windows ignores injected input aimed at apps running as administrator when Yeddin is not elevated (UIPI).
"""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise ImportError("SendInput only exists on Windows")

import ctypes
import logging
from ctypes import wintypes

from yeddin.domain.ports import EditKey, MouseButton, SystemKey
from yeddin.infrastructure.display import Display
from yeddin.infrastructure.wheel import NOTCH, Wheel

log = logging.getLogger(__name__)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
#: Tag on every injected event, so Yeddin's own input can be told apart from the user's later on.
YEDDIN_EXTRA_INFO = 0x59454444  # "YEDD"

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
#: Virtual-key codes (winuser.h). They are extended keys.
_KEY_CODES = {
    SystemKey.VOLUME_DOWN: 0xAE,
    SystemKey.VOLUME_UP: 0xAF,
    SystemKey.MUTE: 0xAD,
    SystemKey.PLAY_PAUSE: 0xB3,
    SystemKey.NEXT_TRACK: 0xB0,
    SystemKey.PREVIOUS_TRACK: 0xB1,
    SystemKey.NEXT_PAGE: 0x22,
    SystemKey.PREVIOUS_PAGE: 0x21,
    SystemKey.FORWARD: 0x27,
    SystemKey.BACK: 0x25,
}

_CTRL = (0x11, 0x1D)  # virtual-key code, and where it is on the keyboard
#: Virtual-key code, and whether it is an extended key.
_EDIT_KEYS = {
    EditKey.BACKSPACE: (0x08, 0),
    EditKey.ENTER: (0x0D, 0),
    EditKey.LEFT: (0x25, KEYEVENTF_EXTENDEDKEY),
    EditKey.RIGHT: (0x27, KEYEVENTF_EXTENDEDKEY),
}

_BUTTON_FLAGS = {
    MouseButton.LEFT: (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    MouseButton.RIGHT: (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
}

ULONG_PTR = ctypes.c_size_t

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
MONITOR_DEFAULTTONEAREST = 2


class MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    )


class KEYBDINPUT(ctypes.Structure):
    _fields_ = (
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    )


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = (("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD))


class _InputUnion(ctypes.Union):
    _fields_ = (("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT))


class INPUT(ctypes.Structure):
    _fields_ = (("type", wintypes.DWORD), ("u", _InputUnion))


class MONITORINFO(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    )


def display_under_cursor(user32: ctypes.CDLL) -> Display:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    metrics = (SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN)
    left, top, width, height = (user32.GetSystemMetrics(m) for m in metrics)
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    monitor = user32.MonitorFromPoint(point, MONITOR_DEFAULTTONEAREST)
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        r = info.rcMonitor
        return Display(r.left, r.top, r.right - r.left, r.bottom - r.top, (left, top, width, height))
    return Display(left, top, max(width, 1), max(height, 1), (left, top, width, height))


def _user32() -> ctypes.CDLL:
    dll = ctypes.WinDLL("user32", use_last_error=True)
    dll.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
    dll.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
    dll.MonitorFromPoint.restype = wintypes.HMONITOR
    dll.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
    dll.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    dll.SendInput.restype = wintypes.UINT
    return dll


class SendInputPointer:
    """Implements the ``PointerOutput`` port on Windows."""

    def __init__(self) -> None:
        self._user32 = _user32()
        self._display = display_under_cursor(self._user32)
        self._zoom, self._ctrl = Wheel(), False
        log.info("Driving the display %s", self._display)

    @property
    def aspect(self) -> float:
        return self._display.aspect

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        dx, dy = self._display.absolute(x, y)
        self._send(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, dx, dy)

    def press(self, button: MouseButton) -> None:
        self._send(_BUTTON_FLAGS[button][0])

    def release(self, button: MouseButton) -> None:
        self._send(_BUTTON_FLAGS[button][1])

    def scroll(self, units: int) -> None:
        if units:
            self._send(MOUSEEVENTF_WHEEL, data=units & 0xFFFFFFFF)  # a signed amount in an unsigned field

    def zoom(self, units: int) -> None:
        """With Ctrl held, as Windows itself passes a touch zoom on to programs that don't know touch. In whole notches:
        some programs take every message for one."""
        if notches := self._zoom.notches(units):
            self._hold_ctrl(True)
            self._send(MOUSEEVENTF_WHEEL, data=notches * NOTCH & 0xFFFFFFFF)

    def end_zoom(self) -> None:
        self._zoom = Wheel()
        self._hold_ctrl(False)

    def close(self) -> None:
        self.end_zoom()

    def _hold_ctrl(self, down: bool) -> None:
        if down is not self._ctrl:
            self._ctrl = down
            key = KEYBDINPUT(*_CTRL, 0 if down else KEYEVENTF_KEYUP, 0, YEDDIN_EXTRA_INFO)
            _send_inputs(self._user32, [INPUT(INPUT_KEYBOARD, _InputUnion(ki=key))])

    def _send(self, flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
        event = INPUT(INPUT_MOUSE, _InputUnion(mi=MOUSEINPUT(dx, dy, data, flags, 0, YEDDIN_EXTRA_INFO)))
        _send_inputs(self._user32, [event])


class SendInputKeys:
    """Implements the ``KeyOutput`` port on Windows."""

    def __init__(self) -> None:
        self._user32 = _user32()

    def tap(self, key: SystemKey) -> None:
        vk = _KEY_CODES[key]
        events = [
            INPUT(INPUT_KEYBOARD, _InputUnion(ki=KEYBDINPUT(vk, 0, flags, 0, YEDDIN_EXTRA_INFO)))
            for flags in (KEYEVENTF_EXTENDEDKEY, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP)
        ]
        _send_inputs(self._user32, events)


class SendInputText:
    """Implements the ``TextOutput`` port on Windows: characters as they are, whatever the keyboard's layout."""

    def __init__(self) -> None:
        self._user32 = _user32()

    def type(self, text: str) -> None:
        units = memoryview(text.encode("utf-16-le")).cast("H")
        self._send([(0, unit, KEYEVENTF_UNICODE) for unit in units])

    def tap(self, key: EditKey) -> None:
        code, extended = _EDIT_KEYS[key]
        self._send([(code, self._user32.MapVirtualKeyW(code, 0), extended)])

    def close(self) -> None:
        """Nothing to give back."""

    def _send(self, keys: list[tuple[int, int, int]]) -> None:
        events = [
            INPUT(INPUT_KEYBOARD, _InputUnion(ki=KEYBDINPUT(vk, scan, flags | up, 0, YEDDIN_EXTRA_INFO)))
            for vk, scan, flags in keys
            for up in (0, KEYEVENTF_KEYUP)
        ]
        _send_inputs(self._user32, events)


def _send_inputs(user32: ctypes.CDLL, events: list[INPUT]) -> None:
    array = (INPUT * len(events))(*events)
    if user32.SendInput(len(events), array, ctypes.sizeof(INPUT)) != len(events):
        # Blocked by UIPI or a secure desktop (lock screen, UAC prompt): not fatal, keep tracking.
        log.debug("SendInput rejected the event (error %d)", ctypes.get_last_error())
