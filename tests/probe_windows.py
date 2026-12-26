# ruff: noqa
"""Temporary: says whenever another window comes to the front."""

import ctypes
import sys
import time

start, last = time.monotonic(), None
sys.stdout.reconfigure(encoding="utf-8")


def mac_windows():
    from yeddin.infrastructure import mac

    pool = mac._objc().objc_autoreleasePoolPush()
    windows = mac._quartz().CGWindowListCopyWindowInfo(1 | 16, 0)
    found = []
    for i in range(mac.send(windows, "count", returns=ctypes.c_ulong)):
        w = mac.send(windows, "objectAtIndex:", i, types=(ctypes.c_ulong,))

        def get(key, w=w):
            value = mac.send(w, "objectForKey:", mac._string(key), types=(ctypes.c_void_p,))
            text = mac.send(mac.send(value, "description"), "UTF8String", returns=ctypes.c_char_p) if value else b""
            return " ".join(text.decode().split())

        found.append(
            (get("kCGWindowLayer"), get("kCGWindowOwnerName"), get("kCGWindowOwnerPID"), get("kCGWindowBounds"))
        )
    mac._quartz().CFRelease(windows)
    mac._objc().objc_autoreleasePoolPop(pool)
    return [w for w in found if w[0] in ("0", "3", "8", "101", "25") or "ython" in w[1]]


def mac_focus():
    """Everything the element with the keyboard says of itself."""
    from yeddin.infrastructure import mac, mac_fields

    ax = mac_fields._ax()
    ax.AXUIElementCopyAttributeNames.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    ax.CFEqual.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    f = mac_fields.AccessibilityFields()
    app = f._app(mac.app_in_front())
    element = f._get(app, "AXFocusedUIElement")
    if not element or not f._text(element, "AXRole").startswith("AXText"):
        return []
    names, found = ctypes.c_void_p(), []
    ax.AXUIElementCopyAttributeNames(element, ctypes.byref(names))
    for i in range(mac.send(names.value, "count", returns=ctypes.c_ulong)):
        name = mac.send(names.value, "objectAtIndex:", i, types=(ctypes.c_ulong,))
        text = mac.send(name, "UTF8String", returns=ctypes.c_char_p).decode()
        settable, value = ctypes.c_ubyte(), f._get(element, text)
        ax.AXUIElementIsAttributeSettable(element, name, ctypes.byref(settable))
        shown = mac.send(mac.send(value, "description"), "UTF8String", returns=ctypes.c_char_p) if value else b"-"
        found.append(f"{text}{'*' if settable else ''}={' '.join(shown.decode().split())[:40]}")
    return [" ".join(found)]


def win_front():
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = ctypes.c_void_p
    w = ctypes.c_void_p(u.GetForegroundWindow())
    title, kind, pid = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200), ctypes.c_ulong()
    u.GetWindowTextW(w, title, 200)
    u.GetClassNameW(w, kind, 200)
    u.GetWindowThreadProcessId(w, ctypes.byref(pid))
    return [(title.value, kind.value, pid.value)]


while time.monotonic() - start < 60:
    now = mac_focus() if sys.platform == "darwin" else win_front()
    if now != last:
        print(f"   -- {time.monotonic() - start:.1f} s:", *now, sep="\n      -- ", flush=True)
        last = now
    time.sleep(0.05)
