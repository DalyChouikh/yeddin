"""Mouse and keys on a Wayland desktop, as devices of the kernel (``/dev/uinput``).

Wayland has no way for a program to move the cursor, on purpose. The kernel can be given a virtual mouse and keyboard,
and every desktop (GNOME, KDE, Sway, ...) takes them for real ones. That needs access to ``/dev/uinput``, which the
installed package grants to whoever sits at the computer, with ``70-yeddin.rules``; without it, ``allow`` asks for an
administrator's password once.

The mouse gives absolute positions over the whole desktop, like a tablet or the mouse of a virtual machine.
"""

from __future__ import annotations

import sys

if sys.platform != "linux":
    raise ImportError("uinput only exists on Linux")

import fcntl
import logging
import os
import shutil
import struct
import subprocess
import unicodedata
from collections.abc import Iterable
from functools import cache

from yeddin.domain.ports import ControlNotAllowedError, EditKey, MouseButton, NotInLayoutError, SystemKey
from yeddin.infrastructure.display import ABSOLUTE_MAX, Display
from yeddin.infrastructure.wheel import NOTCH, Wheel

log = logging.getLogger(__name__)

PATH = "/dev/uinput"
RULE = 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"'
#: What an administrator runs once. It is shown to nobody but pkexec, and changes nothing but these two files.
_ALLOW = f"""set -e
printf '%s\\n' '{RULE}' > /etc/udev/rules.d/70-yeddin.rules
printf 'uinput\\n' > /etc/modules-load.d/yeddin.conf
modprobe uinput || true
udevadm control --reload-rules
udevadm trigger --action=add --name-match=uinput --settle
"""
_ASK = "Your desktop asks for permission before an app may move the mouse. Yeddin needs it once."
_BY_HAND = "Yeddin may not move the mouse yet. Install the .deb package, or see Linux in the README on GitHub."

# linux/input-event-codes.h
EV_SYN, EV_KEY, EV_REL, EV_ABS = 0, 1, 2, 3
REL_WHEEL, REL_WHEEL_HI_RES = 0x08, 0x0B
ABS_X, ABS_Y = 0, 1
_BUTTONS = {MouseButton.LEFT: 0x110, MouseButton.RIGHT: 0x111}
_KEYS = {
    SystemKey.VOLUME_DOWN: 114,
    SystemKey.VOLUME_UP: 115,
    SystemKey.MUTE: 113,
    SystemKey.PLAY_PAUSE: 164,
    SystemKey.NEXT_TRACK: 163,
    SystemKey.PREVIOUS_TRACK: 165,
    SystemKey.PREVIOUS_PAGE: 104,
    SystemKey.NEXT_PAGE: 109,
    SystemKey.FORWARD: 106,
    SystemKey.BACK: 105,
}
_EDIT_KEYS = {EditKey.BACKSPACE: 14, EditKey.ENTER: 28, EditKey.LEFT: 105, EditKey.RIGHT: 106}
_SHIFT, _ALTGR, _CTRL = 42, 100, 29
_X_OFFSET = 8  # an X keycode is the kernel's plus this
# linux/uinput.h
UI_DEV_CREATE, UI_DEV_SETUP, UI_ABS_SETUP = 0x5501, 0x405C5503, 0x401C5504
UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_RELBIT, UI_SET_ABSBIT = 0x40045564, 0x40045565, 0x40045566, 0x40045567
_BUS_VIRTUAL, _VENDOR = 0x06, 0x4753  # "GS"


def _open() -> int:
    try:
        return os.open(PATH, os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as exc:
        log.info("%s: %s", PATH, exc)
        if shutil.which("pkexec"):
            raise ControlNotAllowedError(_ASK, allow) from exc
        raise ControlNotAllowedError(_BY_HAND) from exc


def allow() -> bool:
    """Ask for an administrator's password and let the user at the screen use ``/dev/uinput``, now and from now on."""
    done = subprocess.run(["pkexec", "/bin/sh", "-c", _ALLOW], check=False)  # noqa: S603, S607 - fixed text
    log.info("Asking for %s ended with %d", PATH, done.returncode)
    return os.access(PATH, os.W_OK)


def event(kind: int, code: int, value: int) -> bytes:
    """A struct input_event; the kernel fills in the time."""
    return struct.pack("@llHHi", 0, 0, kind, code, value)


class Device:
    """A virtual device. It lives until the program ends."""

    def __init__(self, name: str, product: int, keys: Iterable[int], *, pointer: bool) -> None:
        self._fd = _open()
        fcntl.ioctl(self._fd, UI_SET_EVBIT, EV_KEY)
        for key in keys:
            fcntl.ioctl(self._fd, UI_SET_KEYBIT, key)
        if pointer:
            fcntl.ioctl(self._fd, UI_SET_EVBIT, EV_REL)
            for wheel in (REL_WHEEL, REL_WHEEL_HI_RES):
                fcntl.ioctl(self._fd, UI_SET_RELBIT, wheel)
            fcntl.ioctl(self._fd, UI_SET_EVBIT, EV_ABS)
            for axis in (ABS_X, ABS_Y):
                fcntl.ioctl(self._fd, UI_SET_ABSBIT, axis)
                absinfo = (0, 0, ABSOLUTE_MAX, 0, 0, 0)  # value, minimum, maximum, fuzz, flat, resolution
                fcntl.ioctl(self._fd, UI_ABS_SETUP, struct.pack("@Hxx6i", axis, *absinfo))
        identity = (_BUS_VIRTUAL, _VENDOR, product, 1)
        fcntl.ioctl(self._fd, UI_DEV_SETUP, struct.pack("@4H80sI", *identity, name.encode(), 0))
        fcntl.ioctl(self._fd, UI_DEV_CREATE)
        log.info("Created the device %s", name)

    def send(self, *events: tuple[int, int, int]) -> None:
        try:
            os.write(self._fd, b"".join(event(*e) for e in (*events, (EV_SYN, 0, 0))))
        except BlockingIOError:
            log.debug("The kernel's queue is full")


# One of each for the whole run: a desktop takes up to a second to notice a new device, and misses what comes before.
@cache
def _mouse() -> Device:
    return Device("Yeddin mouse", 1, _BUTTONS.values(), pointer=True)


@cache
def _keyboard() -> Device:
    return Device("Yeddin keys", 2, [*_KEYS.values(), _CTRL], pointer=False)


class UInputPointer:
    """Implements the ``PointerOutput`` port on Wayland."""

    def __init__(self, display: Display) -> None:
        self._device, self._display = _mouse(), display
        self._keys = _keyboard()  # it has the Ctrl key
        self._wheel, self._zoom, self._ctrl = Wheel(), Wheel(), False
        log.info("Driving the display %s", display)

    @property
    def aspect(self) -> float:
        return self._display.aspect

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        ax, ay = self._display.absolute(x, y)
        self._device.send((EV_ABS, ABS_X, ax), (EV_ABS, ABS_Y, ay))

    def press(self, button: MouseButton) -> None:
        self._device.send((EV_KEY, _BUTTONS[button], 1))

    def release(self, button: MouseButton) -> None:
        self._device.send((EV_KEY, _BUTTONS[button], 0))

    def scroll(self, units: int) -> None:
        if not units:
            return
        notches = self._wheel.notches(units)  # for programs that don't know fine scrolling
        whole = ((EV_REL, REL_WHEEL, notches),) if notches else ()
        self._device.send((EV_REL, REL_WHEEL_HI_RES, units), *whole)

    def zoom(self, units: int) -> None:
        if notches := self._zoom.notches(units):
            self._hold_ctrl(True)
            self._device.send((EV_REL, REL_WHEEL_HI_RES, notches * NOTCH), (EV_REL, REL_WHEEL, notches))

    def end_zoom(self) -> None:
        self._zoom = Wheel()
        self._hold_ctrl(False)

    def close(self) -> None:
        self.end_zoom()

    def _hold_ctrl(self, down: bool) -> None:
        if down is not self._ctrl:
            self._ctrl = down
            self._keys.send((EV_KEY, _CTRL, int(down)))


class UInputKeys:
    """Implements the ``KeyOutput`` port on Wayland."""

    def __init__(self) -> None:
        self._device = _keyboard()

    def tap(self, key: SystemKey) -> None:
        for down in (1, 0):
            self._device.send((EV_KEY, _KEYS[key], down))


@cache
def _typewriter() -> Device:
    return Device("Yeddin keyboard", 3, range(1, 128), pointer=False)


class UInputText:
    """Implements the ``TextOutput`` port on Wayland. A device has keys, not characters: only those of the desktop's
    own layout can be typed. Its X server for older programs knows the layout."""

    def __init__(self) -> None:
        self._device = _typewriter()

    def type(self, text: str) -> None:
        from yeddin.infrastructure.x11 import Connection, keymap

        connection = Connection()
        try:
            known = keymap(connection)
        finally:
            connection.close()
        lacks = False
        for char in text:
            # Of a letter with an accent that the layout lacks, the letter is better than nothing.
            stroke = known.get(char) or known.get(unicodedata.normalize("NFD", char)[0])
            if stroke is None:
                lacks = True
                continue
            held = [key for bit, key in ((1, _SHIFT), (2, _ALTGR)) if stroke.level & bit]
            self._press([*held, stroke.code - _X_OFFSET])
        if lacks:
            raise NotInLayoutError

    def tap(self, key: EditKey) -> None:
        self._press([_EDIT_KEYS[key]])

    def close(self) -> None:
        """The device goes with Yeddin."""

    def _press(self, keys: list[int]) -> None:
        for key in keys:
            self._device.send((EV_KEY, key, 1))
        for key in reversed(keys):
            self._device.send((EV_KEY, key, 0))
