"""Temporary: what lies above what when Windows' search is open."""
import base64, ctypes, io, subprocess, sys, threading, time, traceback
from ctypes import wintypes, byref
sys.path.insert(0, "src")
u = ctypes.WinDLL("user32", use_last_error=True); k = ctypes.WinDLL("kernel32", use_last_error=True); a = ctypes.WinDLL("advapi32", use_last_error=True)
u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
for f in ("GetForegroundWindow", "WindowFromPoint", "GetAncestor", "FindWindowW", "FindWindowExW", "GetWindow", "GetTopWindow"): getattr(u, f).restype = ctypes.c_void_p
u.WindowFromPoint.argtypes = (wintypes.POINT,); u.GetAncestor.argtypes = (ctypes.c_void_p, ctypes.c_uint); u.GetWindow.argtypes = (ctypes.c_void_p, ctypes.c_uint); u.GetTopWindow.argtypes = (ctypes.c_void_p,)
u.FindWindowExW.argtypes = (ctypes.c_void_p, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR)
u.SetWindowPos.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
for f in ("GetClassNameW", "GetWindowTextW"): getattr(u, f).argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int)
u.GetWindowRect.argtypes = (ctypes.c_void_p, ctypes.c_void_p); u.GetWindowThreadProcessId.argtypes = (ctypes.c_void_p, ctypes.c_void_p); u.IsWindowVisible.argtypes = (ctypes.c_void_p,)
u.GetWindowBand.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
k.OpenProcess.restype = ctypes.c_void_p; k.CloseHandle.argtypes = (ctypes.c_void_p,)
k.QueryFullProcessImageNameW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_void_p)
a.OpenProcessToken.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p)
a.GetTokenInformation.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p)
def tell(w):
    if not w: return "nothing"
    c, t, r, p, b = ctypes.create_unicode_buffer(99), ctypes.create_unicode_buffer(99), wintypes.RECT(), wintypes.DWORD(), wintypes.DWORD()
    u.GetClassNameW(w, c, 99); u.GetWindowTextW(w, t, 99); u.GetWindowRect(w, byref(r)); u.GetWindowThreadProcessId(w, byref(p)); u.GetWindowBand(w, byref(b))
    h = k.OpenProcess(0x1000, 0, p.value); name = ctypes.create_unicode_buffer(300); n = wintypes.DWORD(300); il = "?"; ui = "?"
    if h:
        k.QueryFullProcessImageNameW(h, 0, name, byref(n)); tok = ctypes.c_void_p()
        if a.OpenProcessToken(h, 8, byref(tok)):
            buf = ctypes.create_string_buffer(256); m = wintypes.DWORD()
            if a.GetTokenInformation(tok, 25, buf, 256, byref(m)):
                sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]; s = ctypes.string_at(sid, 12); il = hex(int.from_bytes(s[8:12], "little"))
            v = wintypes.DWORD()
            if a.GetTokenInformation(tok, 26, byref(v), 4, byref(m)): ui = v.value
            k.CloseHandle(tok)
        k.CloseHandle(h)
    return f"{w:#x} {c.value!r} {t.value!r} {name.value.split(chr(92))[-1]} level {il} uiaccess {ui} band {b.value} visible {bool(u.IsWindowVisible(w))} rect {(r.left, r.top, r.right, r.bottom)}"
class KI(ctypes.Structure): _fields_ = (("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_void_p))
class MI(ctypes.Structure): _fields_ = (("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_void_p))
class U(ctypes.Union): _fields_ = (("k", KI), ("m", MI))
class IN(ctypes.Structure): _fields_ = (("type", wintypes.DWORD), ("u", U))
def send(*x):
    r = (IN * len(x))(*x); n = u.SendInput(len(x), r, ctypes.sizeof(IN)); print("sent", n, "of", len(x), "error", ctypes.get_last_error() if n != len(x) else 0, flush=True)
def key(vk, up=False): return IN(1, U(k=KI(vk, 0, 2 if up else 0, 0, None)))
def uni(c, up=False): return IN(1, U(k=KI(0, ord(c), 4 | (2 if up else 0), 0, None)))
def click(x, y):
    u.SetCursorPos(x, y); time.sleep(.2); send(IN(0, U(m=MI(0, 0, 0, 2, 0, None)))); time.sleep(.08); send(IN(0, U(m=MI(0, 0, 0, 4, 0, None))))
def shot(name, scale=2):
    try:
        from PIL import ImageGrab
        im = ImageGrab.grab(); im = im.resize((im.width // scale, im.height // scale)); b = io.BytesIO(); im.convert("RGB").save(b, "JPEG", quality=45); t = base64.b64encode(b.getvalue()).decode()
        print(f"PICTURE {name} {im.size} {len(t)}"); [print("#" + t[i:i + 180]) for i in range(0, len(t), 180)]; print("END", flush=True)
    except Exception: traceback.print_exc()
import tkinter as tk
box = {}
def ours():
    r = tk.Tk(); r.overrideredirect(True); r.attributes("-topmost", True); W, H = r.winfo_screenwidth(), r.winfo_screenheight(); r.configure(bg="magenta"); r.geometry(f"{W*7//10}x{H*4//10}+{W*15//100}+{H*50//100}")
    r.update(); box["w"] = u.GetAncestor(r.winfo_id(), 2); box["size"] = (W, H); r.mainloop()
threading.Thread(target=ours, daemon=True).start(); time.sleep(2); mine = box["w"]; W, H = box["size"]
print("screen", W, H, "ours", tell(mine)); mid = wintypes.POINT(W // 2, H * 7 // 10); low = wintypes.POINT(W * 2 // 10, H * 7 // 10)
def who(step):
    print("---", step); print(" front:", tell(u.GetForegroundWindow())); print(" at the middle of ours:", tell(u.GetAncestor(u.WindowFromPoint(mid), 2))); print(" at the left of ours:", tell(u.GetAncestor(u.WindowFromPoint(low), 2)), flush=True)
def field():
    from yeddin.infrastructure.win_fields import AutomationFields
    f = AutomationFields(); print(" text field:", f.focused(), flush=True); f.close()
who("before")
for name, keys in (("search", (0x5B, 0x53)), ("start", (0x5B,))):
    send(*[key(v) for v in keys], *[key(v, True) for v in reversed(keys)]); time.sleep(5); who(name); shot(name)
    try: field()
    except Exception: traceback.print_exc()
    w = u.GetForegroundWindow(); r = wintypes.RECT(); u.GetWindowRect(w, byref(r))
    print("raise ours:", u.SetWindowPos(mine, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x13)); time.sleep(.5); who(name + ", ours raised")
    for what, args in (("moved up", (r.left, r.top - H // 3, 0, 0, 0x15)), ("made lower", (0, 0, r.right - r.left, (r.bottom - r.top) // 2, 0x16)), ("moved to the side", (0, r.top, 0, 0, 0x15))):
        ctypes.set_last_error(0); ok = u.SetWindowPos(w, None, *args); print(what, ok, ctypes.get_last_error()); time.sleep(1.5); print("  ", tell(w), flush=True); shot(name + " " + what, 3)
    send(*[x for c in "hi" for x in (uni(c), uni(c, True))]); time.sleep(1.5); who(name + " typed"); shot(name + " typed")
    send(key(0x1B), key(0x1B, True)); time.sleep(.5); send(key(0x1B), key(0x1B, True)); time.sleep(1.5)
# Windows' own touch keyboard
print("=== touch keyboard"); 
try: subprocess.Popen([r"C:\Program Files\Common Files\microsoft shared\ink\TabTip.exe"], shell=True)
except Exception: traceback.print_exc()
time.sleep(4); send(key(0x5B), key(0x53), key(0x53, True), key(0x5B, True)); time.sleep(4)
def toggle():
    ole = ctypes.WinDLL("ole32"); ole.CoInitializeEx(None, 0); import uuid
    g = lambda s: ctypes.create_string_buffer(uuid.UUID(s).bytes_le, 16); p = ctypes.c_void_p()
    hr = ole.CoCreateInstance(g("4ce576fa-83dc-4f88-951c-9d0782b4e376"), None, 1 | 4, g("37c994e7-432b-4834-a2f7-dce1f13b834b"), byref(p)); print("invocation", hex(hr & 0xFFFFFFFF))
    if p:
        t = ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents; u.GetDesktopWindow.restype = ctypes.c_void_p; print("toggle", hex(ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(t[3])(p, u.GetDesktopWindow()) & 0xFFFFFFFF))
try: toggle()
except Exception: traceback.print_exc()
time.sleep(4); who("touch keyboard"); shot("touch")
seen = []
@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def each(w, _):
    t = tell(w)
    if "visible True" in t: seen.append(t)
    return True
u.EnumWindows(each, None); print("\n".join(seen[:40]))
