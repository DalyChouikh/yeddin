# ruff: noqa
"""How a browser's page feels while Yeddin asks about text fields: python browser.py EXE"""

import http.server, json, subprocess, sys, tempfile, threading, time
from yeddin.infrastructure.win_fields import AutomationFields

PAGE = """<!doctype html><title>page</title><input autofocus id=i><div id=d></div><script>
let h='';for(let k=0;k<ROWS;k++)h+='<div><a href="#'+k+'">Row '+k+'</a> <span>text '+k+'</span> <button>b</button></div>';d.innerHTML=h;i.focus();
let last=performance.now(),g=[],n=0;function f(t){g.push(t-last);last=t;n++;
 const c=d.children;for(let k=0;k<20;k++){const e=c[(n*37+k*101)%c.length];e.children[1].textContent='text '+n+' '+k}
 requestAnimationFrame(f)}requestAnimationFrame(f);
setInterval(()=>{const s=g.slice().sort((a,b)=>a-b);g=[];if(s.length)fetch('/r',{method:'POST',body:JSON.stringify([s.length,+s[s.length>>1].toFixed(1),+s[s.length-1].toFixed(1),document.hasFocus()])})},2000)
</script>"""
rows = []


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE.replace("ROWS", str(R)).encode())

    def do_POST(self):
        rows.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a): ...


s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=s.serve_forever, daemon=True).start()
exe = sys.argv[1]
url = f"http://127.0.0.1:{s.server_port}/"


def run(f, name, seconds):
    rows.clear()
    end = time.time() + seconds
    asked = []
    while time.time() < end:
        if f:
            t = time.perf_counter()
            f.prepare()
            got = f.focused()
            asked.append((time.perf_counter() - t) * 1000)
        time.sleep(1)
    a = sorted(asked)
    print(
        f"{exe.split(chr(92))[-1]} {R} rows, {name}: [frames in 2 s, median gap ms, worst gap ms, focus] {rows[1:]}",
        f"; asking took median {a[len(a) // 2]:.0f}, worst {a[-1]:.0f} ms; field: {got}" if a else "",
        flush=True,
    )


for R in (300, 6000):
    args = (
        [exe, url]
        if "firefox" in exe
        else [
            exe,
            f"--user-data-dir={tempfile.mkdtemp()}",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            url,
        ]
    )
    p = subprocess.Popen(args)
    time.sleep(8)
    run(None, "nobody asks", 14)
    f = AutomationFields()
    run(f, "Yeddin asks each second", 20)
    f.close()
    run(None, "after it", 14)
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", exe.split("\\")[-1]], capture_output=True)
    time.sleep(2)
