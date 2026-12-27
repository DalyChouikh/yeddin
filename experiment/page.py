# ruff: noqa
"""How a large page feels with Yeddin asking about text fields from the start, or without: python page.py BROWSER CASE..."""

import http.server
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

from yeddin.bootstrap import build_fields
from yeddin.domain.ports import MouseButton

PAGE = """<!doctype html><title>page</title><input autofocus id=i><div id=d></div><script>
let h='';for(let k=0;k<ROWS;k++)h+='<div><a href="#'+k+'">Row '+k+'</a> <span>text '+k+'</span> <button>b</button></div>';d.innerHTML=h;i.focus();
let last=performance.now(),g=[],n=0;function f(t){g.push(t-last);last=t;n++;
 if(n%EVERY==0){const c=d.children;for(let k=0;k<20;k++){const e=c[(n*37+k*101)%c.length];e.children[1].textContent='text '+n+' '+k}}
 requestAnimationFrame(f)}requestAnimationFrame(f);
setInterval(()=>{const s=g.slice().sort((a,b)=>a-b);g=[];if(s.length)fetch('/r',{method:'POST',body:JSON.stringify([s.length,Math.round(s[s.length-1]),document.hasFocus()?1:0])})},2000)
</script>"""
PREFS = """user_pref("browser.aboutwelcome.enabled", false);user_pref("termsofuse.bypassNotification", true);
user_pref("browser.preonboarding.enabled", false);user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("browser.shell.checkDefaultBrowser", false);user_pref("trailhead.firstrun.didSeeAboutWelcome", true);"""
rows = []


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE.replace("ROWS", q.get("rows", "9")).replace("EVERY", q.get("every", "1")).encode())

    def do_POST(self):
        rows.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a): ...


s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=s.serve_forever, daemon=True).start()
name = sys.argv[1]


def pointer():
    if sys.platform == "win32":
        from yeddin.infrastructure.win_input import SendInputPointer as Pointer
    elif sys.platform == "darwin":
        from yeddin.infrastructure.mac import QuartzPointer as Pointer
    else:
        from yeddin.infrastructure.x11 import XTestPointer as Pointer
    return Pointer()


mouse = pointer()

for case in sys.argv[2:]:
    n, every, how = case.split(":")
    url = f"http://127.0.0.1:{s.server_port}/?rows={n}&every={every}"
    fields = build_fields() if how == "asked" else None
    profile = tempfile.mkdtemp()
    if "irefox" in name:
        Path(profile, "user.js").write_text(PREFS)
    flags = ["-no-remote", "-profile", profile]
    if "irefox" not in name:
        flags = [f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--password-store=basic"]
    quiet = subprocess.DEVNULL
    program = subprocess.Popen([name, *flags, url], stdin=quiet, stdout=quiet, stderr=quiet, start_new_session=True)
    print("started", case, flush=True)
    rows.clear()
    took, got, end, clicked = [], None, time.time() + 40, False
    while time.time() < end:
        t = time.perf_counter()
        if fields:
            fields.prepare()
            got = fields.focused() or got
            took.append(round((time.perf_counter() - t) * 1000))
        time.sleep(1)
        if not clicked and len(rows) >= 2:  # into the page, so that it has the keyboard
            clicked = True
            rows.append("click")
            mouse.move_to(0.2, 0.55)
            time.sleep(0.2)
            mouse.press(MouseButton.LEFT)
            time.sleep(0.1)
            mouse.release(MouseButton.LEFT)
    print(f"{name} {case} [frames in 2 s, worst gap ms, focus] {rows} asking took {took} {got}", flush=True)
    if fields:
        fields.close()
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(program.pid)], capture_output=True)
    else:
        os.killpg(program.pid, signal.SIGKILL)
    time.sleep(3)
