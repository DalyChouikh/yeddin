"""Mouse, keys and shortcut on Linux, against a real X server (Xvfb) and, where there is one, the real kernel device."""

import json
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

if sys.platform != "linux":
    pytest.skip("Linux only", allow_module_level=True)

from yeddin.domain.ports import ControlNotAllowedError, MouseButton, NotInLayoutError, SystemKey
from yeddin.infrastructure import uinput
from yeddin.infrastructure.camera import linux_cameras
from yeddin.infrastructure.display import Display
from yeddin.infrastructure.wheel import Wheel
from yeddin.infrastructure.x11 import Connection, XHotkey, XTestKeys, XTestPointer, XTestText

WIDTH, HEIGHT = 1280, 720


@pytest.fixture(scope="module")
def x_server():
    if not shutil.which("Xvfb"):
        pytest.skip("needs Xvfb")
    reader, writer = os.pipe()
    server = subprocess.Popen(  # noqa: S603
        # Without -noreset it starts afresh when its last program leaves, and refuses the next one meanwhile.
        ["Xvfb", "-noreset", "-displayfd", str(writer), "-screen", "0", f"{WIDTH}x{HEIGHT}x24"],  # noqa: S607
        pass_fds=[writer],
        stderr=-3,
    )
    os.close(writer)
    number = os.read(reader, 16).decode().strip()
    before, os.environ["DISPLAY"] = os.environ.get("DISPLAY"), f":{number}"
    yield
    if before is None:
        del os.environ["DISPLAY"]
    else:
        os.environ["DISPLAY"] = before
    server.terminate()
    server.wait()


class Listener:
    """Another program: a window over the whole screen that writes down what reaches it."""

    KEY_PRESS, KEY_RELEASE, PRESS, RELEASE, MOTION = 2, 3, 4, 5, 6

    def __init__(self):
        import ctypes

        self.c = Connection()
        x = self.c.x
        x.XCreateSimpleWindow.argtypes = (ctypes.c_void_p, ctypes.c_ulong, *(ctypes.c_int,) * 2, *(ctypes.c_uint,) * 3,
                                          *(ctypes.c_ulong,) * 2)  # fmt: skip
        x.XCreateSimpleWindow.restype = ctypes.c_ulong
        self.window = window = x.XCreateSimpleWindow(self.c.display, self.c.root, 0, 0, WIDTH, HEIGHT, 0, 0, 0)
        x.XSelectInput.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long)
        x.XSelectInput(self.c.display, window, 0b1001111)  # keys, buttons, motion
        x.XMapWindow.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        x.XMapWindow(self.c.display, window)
        x.XSync(self.c.display, 0)
        x.XSetInputFocus.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
        x.XSetInputFocus(self.c.display, window, 1, 0)
        x.XSync(self.c.display, 0)

    def heard(self, wait=0.2):
        import ctypes

        time.sleep(wait)
        events, buffer = [], ctypes.create_string_buffer(192)
        while self.c.x.XPending(self.c.display):
            self.c.x.XNextEvent(self.c.display, buffer)
            kind = struct.unpack_from("i", buffer)[0]
            # XKeyEvent and XButtonEvent: x, y at 64, 68; the button or key code at 84
            if kind in (self.KEY_PRESS, self.KEY_RELEASE, self.PRESS, self.RELEASE, self.MOTION):
                events.append((kind, *struct.unpack_from("ii", buffer, 64), struct.unpack_from("I", buffer, 84)[0]))
        return events


@pytest.fixture
def program(x_server):
    listener = Listener()
    listener.heard()
    yield listener
    listener.c.close()


def test_the_cursor_reaches_every_corner(program):
    pointer = XTestPointer()
    assert pointer.aspect == pytest.approx(WIDTH / HEIGHT)
    for place, pixel in {
        (0, 0): (0, 0),
        (1, 1): (WIDTH - 1, HEIGHT - 1),
        (0.5, 0.5): (640, 360),
        (2, -1): (1279, 0),
    }.items():
        pointer.move_to(*place)
        time.sleep(0.02)
        assert program.c.cursor() == pytest.approx(pixel, abs=1)
    pointer.close()
    pointer.move_to(0.1, 0.1)  # late, from the gliding thread: must not crash


def test_clicks_drags_and_the_wheel_reach_the_program_under_the_cursor(program):
    pointer = XTestPointer()
    pointer.move_to(0.25, 0.5)
    pointer.press(MouseButton.LEFT)
    pointer.move_to(0.5, 0.5)
    pointer.release(MouseButton.LEFT)
    pointer.press(MouseButton.RIGHT)
    pointer.release(MouseButton.RIGHT)
    pointer.scroll(240)
    pointer.scroll(-120)
    heard = program.heard()
    buttons = [(kind, x, code) for kind, x, _, code in heard if kind in (Listener.PRESS, Listener.RELEASE)]
    down, up = Listener.PRESS, Listener.RELEASE
    assert [(k, c) for k, _, c in buttons] == [
        (down, 1), (up, 1), (down, 3), (up, 3), *[(down, 4), (up, 4)] * 2, (down, 5), (up, 5)
    ]  # fmt: skip
    assert buttons[0][1] == pytest.approx(320, abs=1)
    assert buttons[1][1] == pytest.approx(640, abs=1), "the drag ends where the cursor went"
    pointer.close()


def test_a_zoom_holds_ctrl_until_it_ends(program):
    pointer = XTestPointer()
    pointer.move_to(0.5, 0.5)
    for units in (60, 60, 120, -60, -60):
        pointer.zoom(units)
    pointer.end_zoom()
    pointer.end_zoom()
    pointer.scroll(120)
    pointer.zoom(120)
    pointer.close()  # the camera stops in the middle of it
    heard = [(kind, code) for kind, _, _, code in program.heard() if kind != Listener.MOTION]
    down, up = ((kind, program.c.keycode(CONTROL)) for kind in (Listener.KEY_PRESS, Listener.KEY_RELEASE))
    turn = [(Listener.PRESS, 4), (Listener.RELEASE, 4)]
    back = [(Listener.PRESS, 5), (Listener.RELEASE, 5)]
    assert heard == [down, *turn, *turn, *back, up, *turn, down, *turn, up]


def test_small_turns_of_the_wheel_add_up():
    wheel = Wheel()
    assert [wheel.notches(50) for _ in range(5)] == [0, 0, 1, 0, 1]
    assert wheel.notches(-60) == 0, "turning back starts from nothing"
    assert wheel.notches(-60) == -1


def test_every_key_exists_and_arrives(program):
    keys = XTestKeys()
    for key in SystemKey:
        keys.tap(key)
    kinds = [e[0] for e in program.heard()]
    # Volume and track keys may be held by a desktop; here nobody does.
    assert kinds.count(Listener.KEY_PRESS) == len(SystemKey) == kinds.count(Listener.KEY_RELEASE)


ARABIC = "أذكرت أنجبت التماس من يتولى تدبير المنزل، وقد يحكم الأيام من كان جاهلا؟ غضة خائفة ظ ؤ ث ش ز ط ص"
MORE = [" Déjà vu, OK 5 €, Łódź, ", "ΑΒΓΔΕ αβγδε שלום עולם גדף ", ARABIC]


@pytest.mark.parametrize(
    ("texts", "seconds", "other_layouts"),
    [
        pytest.param([ARABIC, ARABIC], "0.02", False, id="a slow program"),
        pytest.param([ARABIC, *MORE], "0", False, id="more letters than there are keys for"),
        pytest.param([ARABIC, *MORE], "0", True, id="another layout for each"),
    ],
)
def test_letters_that_the_layout_lacks_arrive_even_with_caps_lock(x_server, tmp_path, texts, seconds, other_layouts):
    report, wanted = tmp_path / "report.json", "".join(texts)
    script = [sys.executable, str(Path(__file__).with_name("text_program.py")), str(report), seconds]
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
    program = subprocess.Popen(script, env=env)  # noqa: S603

    def until(so):
        for _ in range(300):
            time.sleep(0.05)
            if report.exists() and so(seen := json.loads(report.read_text())):
                return seen
        raise AssertionError(report.read_text() if report.exists() else "it doesn't start")

    text, pointer = XTestText(), XTestPointer()
    try:
        x, y = until(lambda seen: True)["field"]
        pointer.move_to(x / WIDTH, y / HEIGHT)
        pointer.press(MouseButton.LEFT)
        pointer.release(MouseButton.LEFT)
        until(lambda seen: seen["keyboard"])
        press_shortcut(text._c, CAPS_LOCK)
        for part, layout in zip(texts, ("fr", "us,ara", "de", "us"), strict=False):
            text.type(part)
            if other_layouts:
                time.sleep(1)  # no program could read the first text with the second layout
                subprocess.run(["setxkbmap", layout], check=True)  # noqa: S603, S607
        assert text._caps_lock()  # as it was
        press_shortcut(text._c, CAPS_LOCK)
        until(lambda seen: seen["text"] == wanted)
    finally:
        text.close()
        pointer.close()
        program.kill()
        program.wait()


def test_on_wayland_what_the_layout_lacks_is_said(x_server, monkeypatch):
    pressed = []
    monkeypatch.setattr(uinput, "_typewriter", type("Keys", (), {"send": lambda self, *e: pressed.append(e)}))
    with pytest.raises(NotInLayoutError):
        uinput.UInputText().type("نعم ok")
    assert len(pressed) == 6  # the space and two letters, down and up


def press_shortcut(c, *keysyms):
    codes = [c.keycode(k) for k in keysyms]
    for code in codes:
        c.test.XTestFakeKeyEvent(c.display, code, True, 0)
    for code in reversed(codes):
        c.test.XTestFakeKeyEvent(c.display, code, False, 0)
    c.flush()


CONTROL, ALT, CAPS_LOCK, G = 0xFFE3, 0xFFE9, 0xFFE5, ord("g")


def test_the_shortcut_works_in_any_program_and_with_caps_lock(program):
    called = threading.Semaphore(0)
    shortcut = XHotkey(frozenset({"ctrl", "alt"}), "G", called.release)
    assert shortcut.start()
    press_shortcut(program.c, CONTROL, ALT, G)
    assert called.acquire(timeout=2)
    press_shortcut(program.c, CAPS_LOCK)
    press_shortcut(program.c, CONTROL, ALT, G)
    assert called.acquire(timeout=2)
    press_shortcut(program.c, CAPS_LOCK)
    press_shortcut(program.c, CONTROL, G)
    assert not called.acquire(timeout=0.3)
    taken = XHotkey(frozenset({"ctrl", "alt"}), "G", called.release)
    assert not taken.start(), "somebody else holds it"
    shortcut.stop()
    taken = XHotkey(frozenset({"ctrl", "alt"}), "G", called.release)
    assert taken.start()
    taken.stop()


# ------------------------------------------------------------------------------------------------ the kernel's device
def test_the_window_in_front_is_known(program):
    import ctypes

    from yeddin.infrastructure.x11_front import X11Front

    x, display = program.c.x, program.c.display
    x.XInternAtom.argtypes, x.XInternAtom.restype = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int), ctypes.c_ulong
    x.XChangeProperty.argtypes = (ctypes.c_void_p, *(ctypes.c_ulong,) * 3, *(ctypes.c_int,) * 2, ctypes.c_void_p,
                                  ctypes.c_int)  # fmt: skip
    atom = {name: x.XInternAtom(display, name.encode(), 0) for name in (
        "_NET_ACTIVE_WINDOW", "_NET_WM_NAME", "_NET_WM_STATE", "_NET_WM_STATE_FULLSCREEN", "_NET_WM_PID", "UTF8_STRING",
    )}  # fmt: skip

    def tell(window, name, kind, value):  # as a window manager and the program itself do
        text = isinstance(value, bytes)
        data = value if text else (ctypes.c_ulong * len(value))(*value)
        x.XChangeProperty(display, window, atom[name], kind, 8 if text else 32, 0, data, len(value))
        x.XSync(display, 0)

    front = X11Front()
    try:
        assert front.look() is None, "no window manager"
        tell(program.c.root, "_NET_ACTIVE_WINDOW", 33, [program.window])
        tell(program.window, "_NET_WM_NAME", atom["UTF8_STRING"], "Présentation : plans".encode())
        tell(program.window, "_NET_WM_PID", 6, [os.getpid()])
        seen = front.look()
        assert (seen.title, seen.full_screen) == ("Présentation : plans", False)
        assert seen.program == Path("/proc/self/comm").read_text().strip()
        tell(program.window, "_NET_WM_STATE", 4, [atom["_NET_WM_STATE_FULLSCREEN"]])
        assert front.look().full_screen
        assert not front.see_through, "nothing here mixes the windows"
        tell(program.c.root, "_NET_ACTIVE_WINDOW", 33, [0x7FFFFFF])
        assert not front.look().title, "it has closed in between"
    finally:
        front.close()
        x.XDeleteProperty.argtypes = (ctypes.c_void_p, *(ctypes.c_ulong,) * 2)
        x.XDeleteProperty(display, program.c.root, atom["_NET_ACTIVE_WINDOW"])


def test_without_access_the_user_is_asked(monkeypatch, tmp_path):
    monkeypatch.setattr(uinput, "PATH", str(tmp_path / "missing"))
    monkeypatch.setattr(uinput.shutil, "which", lambda _: "/usr/bin/pkexec")
    with pytest.raises(ControlNotAllowedError) as refused:
        uinput.Device("x", 1, [], pointer=True)
    assert refused.value.ask is uinput.allow
    monkeypatch.setattr(uinput.shutil, "which", lambda _: None)
    with pytest.raises(ControlNotAllowedError) as refused:
        uinput.Device("x", 1, [], pointer=True)
    assert refused.value.ask is None


def test_the_installed_rule_is_the_one_the_app_writes():
    rules = Path(__file__).parents[1] / "installer" / "linux" / "70-yeddin.rules"
    assert uinput.RULE in rules.read_text(encoding="utf-8").splitlines()


needs_uinput = pytest.mark.skipif(not os.access("/dev/uinput", os.W_OK), reason="needs access to /dev/uinput")


def our_devices():
    """The virtual mouse and keyboard, and where the kernel put them."""
    pointer = uinput.UInputPointer(Display(0, 0, 1000, 1000, (0, 0, 2000, 1000)))
    keys = uinput.UInputKeys()
    time.sleep(1.0)  # udev names them
    found = {}
    for device in Path("/sys/class/input").glob("event*"):
        found[(device / "device" / "name").read_text(encoding="utf-8").strip()] = f"/dev/input/{device.name}"
    assert {"Yeddin mouse", "Yeddin keys"} <= set(found)
    return pointer, keys, found


@needs_uinput
def test_the_kernel_takes_our_devices_and_passes_everything_on():
    pointer, keys, found = our_devices()
    mouse = os.open(found["Yeddin mouse"], os.O_RDONLY | os.O_NONBLOCK)
    board = os.open(found["Yeddin keys"], os.O_RDONLY | os.O_NONBLOCK)
    pointer.move_to(1.0, 0.5)
    pointer.press(MouseButton.LEFT)
    pointer.release(MouseButton.LEFT)
    pointer.scroll(-90)
    pointer.scroll(-90)
    keys.tap(SystemKey.NEXT_PAGE)
    pointer.zoom(120)
    pointer.end_zoom()

    def read(fd):
        data = os.read(fd, 24 * 64)
        return [e[2:] for e in struct.iter_unpack("@llHHi", data) if e[2] != uinput.EV_SYN]

    moved = read(mouse)
    assert moved[0][:2] == (uinput.EV_ABS, uinput.ABS_X)
    assert moved[0][2] / 65536 * 2000 == pytest.approx(999.5, abs=0.5), "the last pixel of the left display"
    assert moved[2:] == [
        (uinput.EV_KEY, 0x110, 1), (uinput.EV_KEY, 0x110, 0), (uinput.EV_REL, uinput.REL_WHEEL_HI_RES, -90),
        (uinput.EV_REL, uinput.REL_WHEEL_HI_RES, -90), (uinput.EV_REL, uinput.REL_WHEEL, -1),
        (uinput.EV_REL, uinput.REL_WHEEL_HI_RES, 120), (uinput.EV_REL, uinput.REL_WHEEL, 1),
    ]  # fmt: skip
    assert read(board) == [(uinput.EV_KEY, key, down) for key in (109, 29) for down in (1, 0)], "the page key, Ctrl"


@needs_uinput
@pytest.mark.skipif(not shutil.which("libinput"), reason="needs libinput-tools")
def test_a_wayland_desktop_takes_them_for_a_mouse_and_a_keyboard():
    """libinput is what GNOME, KDE, Sway and the others read their mice with."""
    pointer, keys, found = our_devices()
    listener = subprocess.Popen(  # noqa: S603
        ["stdbuf", "-oL", "libinput", "debug-events", "--device", found["Yeddin mouse"], found["Yeddin keys"]],  # noqa: S607
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )  # fmt: skip
    time.sleep(1.0)
    pointer.move_to(1.0, 0.25)
    pointer.press(MouseButton.LEFT)
    pointer.release(MouseButton.LEFT)
    pointer.scroll(120)
    keys.tap(SystemKey.VOLUME_UP)
    time.sleep(0.5)
    listener.terminate()
    heard = listener.communicate(timeout=5)[0]
    print(heard)
    moved = next(line for line in heard.splitlines() if "POINTER_MOTION_ABSOLUTE" in line)
    x, y = (float(n) for n in moved.split("s", 1)[1].split("(")[0].replace("\t", " ").strip().split("/"))
    assert (x, y) == (pytest.approx(49.98, abs=0.1), pytest.approx(25.0, abs=0.1)), "in percent of the whole desktop"
    assert "BTN_LEFT" in heard
    assert "POINTER_SCROLL_WHEEL" in heard
    assert "KEY_VOLUMEUP" in heard


def test_things_that_are_no_camera_are_left_out(tmp_path):
    (tmp_path / "video0").write_bytes(b"")
    (tmp_path / "video1").write_bytes(b"")
    assert linux_cameras(tmp_path) == []
