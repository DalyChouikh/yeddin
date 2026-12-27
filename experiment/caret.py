# ruff: noqa
# fmt: off
"""What a browser says of its caret without its accessibility mode: python caret.py EXE WHAT..."""
import ctypes, http.server, json, os, queue, subprocess, sys, tempfile, threading, time, urllib.parse
from ctypes import byref, c_int, c_long, c_uint32, c_void_p, wintypes
from yeddin.infrastructure import win_fields as wf

ctypes.windll.user32.SetProcessDpiAwarenessContext(c_void_p(-4))
ctypes.windll.ole32.CoInitializeEx(None, 0)
u = ctypes.WinDLL("user32"); o = ctypes.WinDLL("oleacc")
for name in ("GetForegroundWindow", "FindWindowExW", "LoadCursorW"): getattr(u, name).restype = c_void_p
u.FindWindowExW.argtypes = (c_void_p, c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p)
u.GetClassNameW.argtypes = u.GetWindowTextW.argtypes = (c_void_p, ctypes.c_wchar_p, c_int)
u.GetWindowThreadProcessId.argtypes = u.GetWindowRect.argtypes = u.LoadCursorW.argtypes = (c_void_p, c_void_p)
o.AccessibleObjectFromWindow.argtypes = (c_void_p, c_uint32, c_void_p, c_void_p)
# Without a mouse, Windows shows no cursor, unless its keys for the mouse are on.
keys = (wintypes.DWORD * 7)(28, 3, 40, 3000, 0, 0, 0)
print("mouse keys", u.SystemParametersInfoW(0x37, 28, keys, 0), "mouse", u.GetSystemMetrics(19))
IACC = wf._guid("618736e0-3c3d-11cf-810c-00aa00389b71")

class GUI(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("active", c_void_p), ("focus", c_void_p), ("capture", c_void_p), ("menu", c_void_p), ("move", c_void_p), ("caret", c_void_p), ("rc", wintypes.RECT)]
class CUR(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("cursor", c_void_p), ("at", wintypes.POINT)]

def cls(w):
    b = ctypes.create_unicode_buffer(80); u.GetClassNameW(w, b, 80); return b.value

def gui():
    g = GUI(size=ctypes.sizeof(GUI)); u.GetGUIThreadInfo(u.GetWindowThreadProcessId(u.GetForegroundWindow(), None), byref(g)); return g

def cursor():
    c = CUR(size=ctypes.sizeof(CUR)); u.GetCursorInfo(byref(c))
    names = {u.LoadCursorW(None, n): s for n, s in ((32512, "arrow"), (32513, "ibeam"), (32649, "hand"))}
    return names.get(c.cursor, "other") + f"/{c.flags}/{c.cursor}"

def caret(window):
    if not window: return "no window"
    thing = c_void_p()
    if (e := o.AccessibleObjectFromWindow(window, 0xFFFFFFF8, IACC, byref(thing))) or not thing: return f"failed {e & 0xffffffff:#x}"
    me, state = wf._Variant(kind=3, number=0), wf._Variant()
    e1 = wf._call(thing, 14, (wf._Variant, c_void_p), me, byref(state))
    l, t, w, h = c_long(), c_long(), c_long(), c_long()
    e2 = wf._call(thing, 22, (c_void_p,) * 4 + (wf._Variant,), byref(l), byref(t), byref(w), byref(h), me)
    wf._call(thing, 2, ())
    return [hex(state.number & 0xffffffff) if not e1 else "error " + hex(e1 & 0xffffffff), (l.value, t.value, w.value, h.value) if not e2 else "error " + hex(e2 & 0xffffffff)]

def carets():
    front = u.GetForegroundWindow(); g = gui(); begin = time.perf_counter()
    out = dict(front=[cls(front), caret(front)], focus=[cls(g.focus), caret(g.focus)] if g.focus and g.focus != front else g.focus and "the same")
    if g.caret: out["system"] = [cls(g.caret), g.rc.left, g.rc.top, g.rc.right, g.rc.bottom]
    if inner := u.FindWindowExW(front, None, "Chrome_RenderWidgetHostHWND", None): out["page"] = caret(inner)
    return json.dumps(out | {"ms": round((time.perf_counter() - begin) * 1000, 1)})

SMALL = """<!doctype html><title>page</title><style>*{font:16px sans-serif}div.r{height:36px}iframe{border:0;width:600px;height:34px}</style>
<div class=r><input id=input value=abc></div><div class=r><textarea id=textarea rows=1></textarea></div>
<div class=r><div id=editor contenteditable style="width:300px;border:1px solid">write</div></div><div class=r><input id=password type=password value=x></div>
<div class=r><input id=readonly readonly value=fixed></div><div class=r><button id=button>button</button></div>
<div class=r><p id=words style="margin:0">Only some words to read here</p></div><div class=r><a id=link href="#x">a link</a></div>
<div class=r><input id=check type=checkbox></div><div class=r><select id=select><option>one<option>two</select></div>
<div class=r><input id=number type=number value=3></div><div class=r><input id=disabled disabled value=off></div>
<div class=r><iframe id=frame src="http://localhost:PORT/inner"></iframe></div>
<div class=r><input id=late value=late></div><div class=r><canvas id=canvas width=200 height=30 tabindex=0 style="background:#ccc"></canvas></div><div style="height:3000px"></div>
<script>document.addEventListener('mousemove',e=>{const r={dx:e.screenX-e.clientX,dy:e.screenY-e.clientY,ratio:devicePixelRatio};
for(const x of document.querySelectorAll('[id]')){const b=x.getBoundingClientRect();r[x.id]=[b.left+Math.min(b.width/2,60),b.top+b.height/2]}
fetch('/p',{method:'POST',body:JSON.stringify(r)})},{once:true})</script>"""
INNER = """<!doctype html><style>*{font:16px sans-serif;margin:0}</style><input value=inner>"""
BIG = """<!doctype html><title>page</title><input autofocus id=i><div id=d></div><script>
let h='';for(let k=0;k<ROWS;k++)h+='<div><a href="#'+k+'">Row '+k+'</a> <span>text '+k+'</span> <button>b</button></div>';d.innerHTML=h;i.focus();
let last=performance.now(),g=[],n=0;function f(t){g.push(t-last);last=t;n++;
 if(n%EVERY==0){const c=d.children;for(let k=0;k<20;k++){const e=c[(n*37+k*101)%c.length];e.children[1].textContent='text '+n+' '+k}}
 requestAnimationFrame(f)}requestAnimationFrame(f);
setInterval(()=>{const s=g.slice().sort((a,b)=>a-b);g=[];if(s.length)fetch('/r',{method:'POST',body:JSON.stringify([s.length,Math.round(s[s.length-1]),document.hasFocus()?1:0])})},2000)
</script>"""
rows, places = [], queue.Queue()

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        page = SMALL if self.path == "/" else INNER if self.path == "/inner" else BIG.replace("ROWS", q.get("rows", "9")).replace("EVERY", q.get("every", "1"))
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write(page.replace("PORT", str(s.server_port)).encode())
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        places.put(d) if self.path == "/p" else rows.append(d)
        self.send_response(204); self.end_headers()
    def log_message(self, *a): ...

s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=s.serve_forever, daemon=True).start()
EXE = sys.argv[1]
NAME, IMAGE = ("webview", "msedgewebview2.exe") if "web_view" in EXE else ("electron", "electron.exe") if "electron" in EXE else (EXE.split("\\")[-1],) * 2

def browse(path):
    url = f"http://127.0.0.1:{s.server_port}{path}"
    if EXE.startswith("cmd:"): subprocess.Popen(f'{EXE[4:]} "{url}"', shell=True); time.sleep(14)
    else:
        subprocess.Popen([EXE, "-no-remote", "-profile", tempfile.mkdtemp(), url] if "firefox" in EXE else [EXE, f"--user-data-dir={tempfile.mkdtemp()}", "--no-first-run", "--no-default-browser-check", "--new-window", url])
        time.sleep(9)
    settle()

def settle():
    """Its window in front, at a known place."""
    found = []
    @ctypes.WINFUNCTYPE(c_int, c_void_p, c_void_p)
    def each(w, _):
        b = ctypes.create_unicode_buffer(200); u.GetWindowTextW(w, b, 200)
        if u.IsWindowVisible(c_void_p(w)) and b.value: found.append((w, b.value[:40], cls(w)))
        return 1
    u.EnumWindows(each, None)
    print(NAME, "windows", [f[1:] for f in found], flush=True)
    if mine := [f for f in found if f[1].startswith("page")]:
        w = mine[0][0]; p = c_void_p(w)
        u.ShowWindow(p, 1); u.SetWindowPos(p, None, 0, 0, 1000, 720, 0x40)
        if u.GetForegroundWindow() != w: strike(0x12); u.SetForegroundWindow(p)
        time.sleep(1)
        print(NAME, "in front:", cls(u.GetForegroundWindow()), u.GetForegroundWindow() == w, flush=True)

def shut():
    subprocess.run(["taskkill", "/F", "/T", "/IM", IMAGE], capture_output=True); time.sleep(3)

def strike(k):
    u.keybd_event(k, 0, 0, 0); u.keybd_event(k, 0, 2, 0)

def button():
    u.mouse_event(2, 0, 0, 0, 0); time.sleep(0.06); u.mouse_event(4, 0, 0, 0, 0)

def click(x, y):
    u.SetCursorPos(int(x) - 3, int(y)); time.sleep(0.1); u.SetCursorPos(int(x), int(y)); time.sleep(0.3)
    shape = cursor(); button(); return shape

def fields(also_today):
    browse("/")
    for k in range(6): u.SetCursorPos(500 + 7 * k, 400 + 3 * k); time.sleep(0.15)
    try: at = places.get(timeout=8)
    except queue.Empty: print(NAME, "no places, in front", cls(u.GetForegroundWindow()), flush=True); return shut()
    print(NAME, "ratio", at["ratio"], "at", at["dx"], at["dy"], flush=True)
    f = wf.AutomationFields() if also_today else None
    def tell(what, shape=""):
        print(f"{NAME} {what:14} {shape:16} {carets()}", f"| today {f.focused()}" if f else "", flush=True)
    for name in ("words", "input", "button", "textarea", "link", "editor", "check", "password", "readonly", "number", "select", "frame", "words", "late", "disabled", "canvas"):
        x, y = at[name]; shape = click(at["dx"] + x, at["dy"] + y); time.sleep(0.5); tell(name, shape)
        if name == "select": strike(0x1B); time.sleep(0.3)
    y = at["dy"] + at["editor"][1]; click(at["dx"] + 25, y); time.sleep(0.6); button(); time.sleep(0.05); button(); time.sleep(0.5); tell("word selected")
    x, y = at["textarea"]; click(at["dx"] + x, at["dy"] + y); strike(0x41); strike(0x41); time.sleep(0.4); tell("typed")
    u.keybd_event(0x11, 0, 0, 0); strike(0x41); u.keybd_event(0x11, 0, 2, 0); time.sleep(0.4); tell("all selected")
    for _ in range(12): u.mouse_event(0x800, 0, 0, -120, 0); time.sleep(0.05)
    time.sleep(0.6); tell("scrolled away")
    if "ele" not in NAME and "webv" not in NAME:
        shape = click(500, at["dy"] - (40 if "firefox" in EXE else 25)); time.sleep(0.5); tell("address", shape)
    if f: f.close()
    shut()

def smooth(ask, nrows, every, seconds):
    browse(f"/big?rows={nrows}&every={every}")
    if "firefox" in EXE: click(300, 400)  # its first page comes with a bar
    f = wf.AutomationFields() if ask == "today" else None
    rows.clear(); time.sleep(6); before = list(rows); rows.clear(); took, got = [], None
    end = time.time() + seconds
    while time.time() < end:
        t = time.perf_counter()
        if f: f.prepare(); got = f.focused()
        else: got = carets()
        took.append((time.perf_counter() - t) * 1000); time.sleep(1)
    print(f"{NAME} ask={ask} rows={nrows} every={every} [frames in 2 s, worst gap ms, focus] before {before} during {list(rows)} asking took worst {max(took):.0f} ms", got, flush=True)
    if f: f.close()
    shut()

for what in sys.argv[2:]:
    kind, *rest = what.split(":")
    try: fields(rest == ["today"]) if kind == "fields" else smooth(rest[0], int(rest[1]), int(rest[2]), int(rest[3]))
    except Exception:
        import traceback; traceback.print_exc(); shut()
