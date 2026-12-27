# ruff: noqa
"""How a browser's page feels on a Mac or on Linux while Yeddin asks about text fields: python page.py NAME ROWS EVERY..."""

import http.server
import json
import subprocess
import sys
import threading
import time
import urllib.parse

from yeddin.bootstrap import build_fields

PAGE = """<!doctype html><title>page</title><input autofocus id=i><div id=d></div><script>
let h='';for(let k=0;k<ROWS;k++)h+='<div><a href="#'+k+'">Row '+k+'</a> <span>text '+k+'</span> <button>b</button></div>';d.innerHTML=h;i.focus();
let last=performance.now(),g=[],n=0;function f(t){g.push(t-last);last=t;n++;
 if(n%EVERY==0){const c=d.children;for(let k=0;k<20;k++){const e=c[(n*37+k*101)%c.length];e.children[1].textContent='text '+n+' '+k}}
 requestAnimationFrame(f)}requestAnimationFrame(f);
setInterval(()=>{const s=g.slice().sort((a,b)=>a-b);g=[];if(s.length)fetch('/r',{method:'POST',body:JSON.stringify([s.length,Math.round(s[s.length-1]),document.hasFocus()?1:0])})},2000)
</script>"""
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


def run(fields, seconds):
    rows.clear()
    took, got, end = [], None, time.time() + seconds
    while time.time() < end:
        t = time.perf_counter()
        if fields:
            fields.prepare()
            got = fields.focused()
            took.append(round((time.perf_counter() - t) * 1000))
        time.sleep(1)
    return list(rows), took, got


for case in sys.argv[2:]:
    n, every = case.split(":")
    url = f"http://127.0.0.1:{s.server_port}/?rows={n}&every={every}"
    if sys.platform == "darwin":
        extra = ["--args", "--no-first-run", "--no-default-browser-check"] if "Chrome" in name else []
        subprocess.run(["open", "-a", name, url, *extra])
    else:
        subprocess.Popen([name, "--no-remote", "--new-instance", url])
    time.sleep(12)
    before, _, _ = run(None, 6)
    fields = build_fields()
    during, took, got = run(fields, 16)
    fields.close()
    after, _, _ = run(None, 8)
    print(
        f"{name} rows={n} every={every} [frames in 2 s, worst gap ms, focus] before {before} during {during} after {after} asking took {took} ms {got}",
        flush=True,
    )
    subprocess.run(["pkill", "-9", "-f", name])
    time.sleep(3)
