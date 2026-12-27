# ruff: noqa
"""What a browser says of its caret without its accessibility mode: python caret.py EXE; ASK=caret|today|kind|none"""

import ctypes, http.server, json, os, queue, subprocess, sys, tempfile, threading, time, urllib.parse
from ctypes import POINTER, byref, c_int, c_long, c_uint32, c_void_p, wintypes
from yeddin.infrastructure import win_fields as wf

ctypes.windll.user32.SetProcessDpiAwarenessContext(c_void_p(-4))
u = ctypes.WinDLL("user32")
o = ctypes.WinDLL("oleacc")
u.GetForegroundWindow.restype = c_void_p
u.FindWindowExW.restype = c_void_p
u.FindWindowExW.argtypes = (c_void_p, c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p)
u.GetClassNameW.argtypes = (c_void_p, ctypes.c_wchar_p, c_int)
u.GetWindowThreadProcessId.argtypes = (c_void_p, c_void_p)
u.GetWindowRect.argtypes = (c_void_p, c_void_p)
u.LoadCursorW.restype = c_void_p
u.LoadCursorW.argtypes = (c_void_p, c_void_p)
o.AccessibleObjectFromWindow.argtypes = (c_void_p, c_uint32, c_void_p, c_void_p)
IACC = wf._guid("618736e0-3c3d-11cf-810c-00aa00389b71")


class GUI(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("active", c_void_p),
        ("focus", c_void_p),
        ("capture", c_void_p),
        ("menu", c_void_p),
        ("move", c_void_p),
        ("caret", c_void_p),
        ("rc", wintypes.RECT),
    ]


class CUR(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("cursor", c_void_p), ("at", wintypes.POINT)]


def cls(w):
    b = ctypes.create_unicode_buffer(80)
    u.GetClassNameW(w, b, 80)
    return b.value


def gui():
    g = GUI(size=ctypes.sizeof(GUI))
    t = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
    u.GetGUIThreadInfo(t, byref(g))
    return g


def cursor():
    c = CUR(size=ctypes.sizeof(CUR))
    u.GetCursorInfo(byref(c))
    names = {u.LoadCursorW(None, n): s for n, s in ((32512, "arrow"), (32513, "ibeam"), (32649, "hand"))}
    return names.get(c.cursor, "other")


def caret(window):
    if not window:
        return "no window"
    thing = c_void_p()
    if (e := o.AccessibleObjectFromWindow(window, 0xFFFFFFF8, IACC, byref(thing))) or not thing:
        return f"failed {e & 0xFFFFFFFF:#x}"
    me, state = wf._Variant(kind=3, number=0), wf._Variant()
    e1 = wf._call(thing, 14, (wf._Variant, c_void_p), me, byref(state))
    l, t, w, h = c_long(), c_long(), c_long(), c_long()
    e2 = wf._call(thing, 22, (c_void_p,) * 4 + (wf._Variant,), byref(l), byref(t), byref(w), byref(h), me)
    wf._call(thing, 2, ())
    return dict(
        state=hex(state.number & 0xFFFFFFFF) if not e1 else hex(e1 & 0xFFFFFFFF),
        rect=(l.value, t.value, w.value, h.value) if not e2 else hex(e2 & 0xFFFFFFFF),
    )


def carets():
    front = u.GetForegroundWindow()
    g = gui()
    begin = time.perf_counter()
    inner = u.FindWindowExW(front, None, "Chrome_RenderWidgetHostHWND", None)
    out = dict(
        focus=cls(g.focus) if g.focus else None,
        system=(cls(g.caret), g.rc.left, g.rc.top, g.rc.right, g.rc.bottom) if g.caret else None,
        front=caret(front),
        page=caret(inner) if inner else None,
    )
    if g.focus and g.focus not in (front, inner):
        out["focused"] = caret(g.focus)
    return out | {"ms": round((time.perf_counter() - begin) * 1000, 1)}


SMALL = """<!doctype html><title>page</title><style>*{font:20px sans-serif}div.r{height:44px}iframe{border:0;width:600px;height:44px}</style>
<div class=r><input id=input value=abc></div><div class=r><textarea id=textarea rows=1></textarea></div>
<div class=r><div id=editor contenteditable style="width:300px;border:1px solid">write</div></div><div class=r><input id=password type=password value=x></div>
<div class=r><input id=readonly readonly value=fixed></div><div class=r><button id=button>button</button></div>
<div class=r><p id=words style="margin:0">Only some words to read here</p></div><div class=r><a id=link href="#x">a link</a></div>
<div class=r><input id=check type=checkbox></div><div class=r><select id=select><option>one<option>two</select></div>
<div class=r><input id=number type=number value=3></div><div class=r><input id=disabled disabled value=off></div>
<div class=r><iframe id=frame src="http://localhost:PORT/inner"></iframe></div>
<div class=r><input id=late value=late></div><div class=r><canvas id=canvas width=200 height=40 tabindex=0 style="background:#ccc"></canvas></div>
<script>document.addEventListener('mousemove',e=>{const r={dx:e.screenX-e.clientX,dy:e.screenY-e.clientY,ratio:devicePixelRatio};
for(const x of document.querySelectorAll('[id]')){const b=x.getBoundingClientRect();r[x.id]=[b.left+Math.min(b.width/2,60),b.top+b.height/2]}
fetch('/p',{method:'POST',body:JSON.stringify(r)})},{once:true})</script>"""
INNER = """<!doctype html><style>*{font:20px sans-serif;margin:0}</style><input value=inner>"""
BIG = """<!doctype html><title>page</title><input autofocus id=i><div id=d></div><script>
let h='';for(let k=0;k<ROWS;k++)h+='<div><a href="#'+k+'">Row '+k+'</a> <span>text '+k+'</span> <button>b</button></div>';d.innerHTML=h;i.focus();
let last=performance.now(),g=[],n=0;function f(t){g.push(t-last);last=t;n++;
 if(n%EVERY==0){const c=d.children;for(let k=0;k<20;k++){const e=c[(n*37+k*101)%c.length];e.children[1].textContent='text '+n+' '+k}}
 requestAnimationFrame(f)}requestAnimationFrame(f);
setInterval(()=>{const s=g.slice().sort((a,b)=>a-b);g=[];if(s.length)fetch('/r',{method:'POST',body:JSON.stringify([s.length,Math.round(s[s.length-1])])})},2000)
</script>"""
rows, places = [], queue.Queue()


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        page = (
            SMALL
            if self.path == "/"
            else INNER
            if self.path == "/inner"
            else BIG.replace("ROWS", q.get("rows", "9")).replace("EVERY", q.get("every", "1"))
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(page.replace("PORT", str(s.server_port)).encode())

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        places.put(d) if self.path == "/p" else rows.append(d)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a): ...


s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=s.serve_forever, daemon=True).start()
EXE = sys.argv[1]
NAME = EXE.split("\\")[-1]


def browse(path):
    url = f"http://127.0.0.1:{s.server_port}{path}"
    subprocess.Popen(
        [EXE, "-no-remote", "-profile", tempfile.mkdtemp(), url]
        if "firefox" in EXE
        else [
            EXE,
            f"--user-data-dir={tempfile.mkdtemp()}",
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1000,900",
            "--window-position=0,0",
            "--new-window",
            url,
        ]
    )
    time.sleep(9)


def shut():
    subprocess.run(["taskkill", "/F", "/T", "/IM", NAME], capture_output=True)
    time.sleep(2)


def click(x, y):
    u.SetCursorPos(int(x) - 3, int(y))
    time.sleep(0.1)
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.3)
    shape = cursor()
    u.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.06)
    u.mouse_event(4, 0, 0, 0, 0)
    return shape


def fields(also_today):
    browse("/")
    u.SetCursorPos(500, 500)
    time.sleep(0.2)
    u.SetCursorPos(505, 505)
    time.sleep(0.5)
    u.SetCursorPos(509, 505)
    try:
        at = places.get(timeout=10)
    except queue.Empty:
        print("no places", flush=True)
        return shut()
    print(NAME, "ratio", at["ratio"], "front", cls(u.GetForegroundWindow()), flush=True)
    f = wf.AutomationFields() if also_today else None
    for name in (
        "words",
        "input",
        "button",
        "textarea",
        "link",
        "editor",
        "check",
        "password",
        "readonly",
        "number",
        "select",
        "frame",
        "words",
        "late",
        "disabled",
        "canvas",
    ):
        x, y = at[name]
        shape = click(at["dx"] + x, at["dy"] + y)
        time.sleep(0.12)
        early = carets()
        time.sleep(0.4)
        print(
            f"{NAME} {name:9} cursor {shape:5} early {json.dumps(early['page'] or early['front'])} | {json.dumps(carets())}",
            f"| today {f.focused()}" if f else "",
            flush=True,
        )
        if name == "select":
            u.keybd_event(0x1B, 0, 0, 0)
            u.keybd_event(0x1B, 0, 2, 0)
            time.sleep(0.3)
    r = wintypes.RECT()
    u.GetWindowRect(u.GetForegroundWindow(), byref(r))
    for y in (52, 64, 76):
        shape = click(r.left + 400, r.top + y)
        time.sleep(0.5)
        print(f"{NAME} address+{y} cursor {shape}", json.dumps(carets()), flush=True)
    if f:
        f.close()
    shut()


def kind(f):
    element = c_void_p()
    if not wf._call(f._automation, 8, (c_void_p,), byref(element)) and element:
        f._property(element, wf._KIND)
        wf._call(element, 2, ())


def smooth(ask, nrows, every, seconds, then=0):
    browse(f"/big?rows={nrows}&every={every}")
    f = wf.AutomationFields() if ask in ("today", "kind") else None
    rows.clear()
    time.sleep(6)
    before = list(rows)
    rows.clear()
    took = []
    end = time.time() + seconds
    while time.time() < end:
        t = time.perf_counter()
        if ask == "today":
            f.prepare()
            f.focused()
        elif ask == "kind":
            kind(f)
        elif ask == "caret":
            got = carets()
        took.append((time.perf_counter() - t) * 1000)
        time.sleep(1)
    during = list(rows)
    rows.clear()
    after = []
    end = time.time() + then
    while time.time() < end:  # as somebody who goes on using it
        u.SetCursorPos(300 + int(time.time() * 50) % 200, 500)
        u.keybd_event(0x41, 0, 0, 0)
        u.keybd_event(0x41, 0, 2, 0)
        time.sleep(0.4)
    after = list(rows)
    print(
        f"{NAME} ask={ask} rows={nrows} every={every} [frames in 2 s, worst gap ms] before {before} during {during} after {after} asking took worst {max(took):.0f} ms",
        got if ask == "caret" else "",
        flush=True,
    )
    if f:
        f.close()
    shut()


for what in sys.argv[2:]:
    kind_, *rest = what.split(":")
    try:
        fields(rest == ["today"]) if kind_ == "fields" else smooth(
            rest[0], int(rest[1]), int(rest[2]), int(rest[3]), int(rest[4]) if len(rest) > 4 else 0
        )
    except Exception as e:
        import traceback

        traceback.print_exc()
        shut()
