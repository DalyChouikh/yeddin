"""Clicks into a page of a real browser with the real mouse, for test_keyboard.py: python browser_desktop.py EXE

The page is large, and tells how long it stood still. Prints, as the last line, what Yeddin said to each click and the
longest standstill, as JSON."""

import http.server
import json
import subprocess
import sys
import tempfile
import threading
import time

from PySide6.QtCore import Qt

from yeddin.bootstrap import build_fields
from yeddin.domain.ports import MouseButton
from yeddin.ui.keyboard import Watcher

PAGE = """<!doctype html><title>page</title>
<style>*{font:16px sans-serif}textarea{display:block;width:400px;height:200px}
body{height:900px}</style>
<input id=field value=abc> <button id=send onmousedown="event.preventDefault()">Send</button> <input id=fixed readonly>
<p id=words>Only words</p><textarea id=letter></textarea><button id=button>Button</button><div id=rows></div>
<script>let h='';for(let k=0;k<6000;k++)h+='<div><a href="#">Row '+k+'</a> <span>text</span> <button>b</button></div>';
rows.innerHTML=h;const tell=(to,what)=>fetch(to,{method:'POST',body:JSON.stringify(what)});
document.addEventListener('mousemove',e=>{const at={};for(const x of document.querySelectorAll('[id]')){
const b=x.getBoundingClientRect(),r=devicePixelRatio;
at[x.id]=[e.screenX-e.clientX+b.left+b.width/2,e.screenY-e.clientY+b.top+b.height*(x.id=='letter'?.8:.5)].map(n=>n*r)}
tell('/places',at)},{once:true});
let last=performance.now(),worst=0;setInterval(()=>{tell('/still',worst);worst=0},500);
(function f(t){worst=Math.max(worst,t-last);last=t;requestAnimationFrame(f)})(last)</script>"""

places: dict[str, list[float]] = {}
still: list[float] = []


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def do_POST(self):
        told = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/places":
            places.update(told)
        else:
            still.append(told)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_): ...


def until(there, seconds=30):
    end = time.monotonic() + seconds
    while not there() and time.monotonic() < end:
        time.sleep(0.1)
    return there()


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
answers = []
watcher = Watcher(build_fields)
watcher.answered.connect(answers.append, type=Qt.ConnectionType.DirectConnection)
watcher.follow(True)  # as while the keyboard is there
profile = tempfile.mkdtemp()
program = subprocess.Popen(  # noqa: S603
    [
        sys.argv[1], f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--new-window",
        "--window-position=0,0", "--window-size=1000,700", f"http://127.0.0.1:{server.server_port}/",
    ]
)  # fmt: skip
try:
    from ctypes import windll

    from yeddin.infrastructure.win_input import SendInputPointer

    windll.user32.SetProcessDpiAwarenessContext(-4)
    width, height = windll.user32.GetSystemMetrics(0), windll.user32.GetSystemMetrics(1)
    mouse = SendInputPointer()

    def go(x, y):
        mouse.move_to(x / (width - 1), y / (height - 1))

    until(lambda: len(still) > 4)
    for k in range(200):
        go(300 + k % 40, 400)
        time.sleep(0.05)
        if places:
            break
    time.sleep(1)
    still.clear()
    watcher.start()
    time.sleep(2.5)  # it is in front, and Yeddin looks at it
    said = {}
    for name in ("field", "button", "letter", "send", "fixed", "field", "words"):
        go(*places[name])
        time.sleep(0.3)
        answers.clear()
        mouse.press(MouseButton.LEFT)
        time.sleep(0.08)
        mouse.release(MouseButton.LEFT)
        watcher.ask()
        until(lambda: answers, 5)
        said.setdefault(name, answers[0] if answers else "nothing")
        time.sleep(1.2)
    print(json.dumps({"said": said, "longest": round(max(still)), "reports": len(still)}))
finally:
    watcher.end()
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(program.pid)], capture_output=True, check=False)  # noqa: S603, S607
