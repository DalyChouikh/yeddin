# ruff: noqa
"""Temporary: what real programs say of their text fields."""

import http.server
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from yeddin.bootstrap import build_fields

PAGE = """<title>Fields</title><body><p id=page tabindex=-1>Words</p><input id=input><input id=password type=password>
<input id=search type=search><textarea id=textarea></textarea><div id=editable contenteditable>text</div>
<div id=textbox contenteditable role=textbox>text</div><input id=readonly readonly value=x>
<input id=checkbox type=checkbox><button id=button>B</button><select id=select><option>a</select><a id=link href=#>l</a>
<script>async function go(){for(;;){let id=await(await fetch('/next')).text();
document.getElementById(id).focus();await fetch('/done?'+id+document.hasFocus());await new Promise(r=>setTimeout(r,50))}};go()
</script>"""
logging.basicConfig(level=logging.DEBUG, format="    %(message)s", stream=sys.stdout)
IDS = "input button textarea button input readonly".split()
wanted, done = [""], [""]


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/next":
            while not wanted[0]:
                time.sleep(0.02)
            body, kind = wanted[0], "text/plain"
        elif self.path.startswith("/done"):
            wanted[0], done[0], body, kind = "", self.path[6:], "", "text/plain"
        else:
            body, kind = PAGE, "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *_): ...


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/"
fields = build_fields()


def ask(name):
    start, tries = time.monotonic(), []
    for wait in (0.12, 0.6, 1.5):
        time.sleep(max(start + wait - time.monotonic(), 0))
        t = time.monotonic()
        tries.append((fields.focused(), round((time.monotonic() - t) * 1000)))
        if tries[-1][0] is not None:
            break
    if sys.platform == "win32":
        win_details()
    if sys.platform == "darwin":
        mac_details()
    print(f"  {name:22} {'FIELD' if tries[-1][0] is not None else 'no':6} {tries}", flush=True)


def browser(name, command):
    print(name, flush=True)
    done[0] = ""
    try:
        process = subprocess.Popen(command, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    except OSError as exc:
        print("  not there", exc)
        return
    wanted[0] = "page"
    end = time.monotonic() + 25
    while not done[0] and time.monotonic() < end:
        time.sleep(0.02)
    if sys.platform == "darwin" and name == "Firefox":
        try:
            subprocess.run(["open", "-a", "Firefox"], capture_output=True, timeout=10)
        except subprocess.TimeoutExpired:
            print("     couldn't bring it to the front")
    if "slow" in name:
        mac_details(True)
    for _ in range(5):
        t = time.monotonic()
        fields.prepare()
        print("     prepared in", round((time.monotonic() - t) * 1000), "ms")
        time.sleep(1)
    for id_ in IDS:
        wanted[0], done[0] = id_, ""
        end = time.monotonic() + 25
        while not done[0] and time.monotonic() < end:
            time.sleep(0.02)
        if not done[0]:
            print("  the page didn't answer")
            break
        ask(done[0])
    wanted[0] = ""
    process.kill()


def program(name, command, seconds=4.0):
    print(name, flush=True)
    process = subprocess.Popen(command)
    time.sleep(seconds)
    ask(name)
    process.kill()


CHROMIUM = ["--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-component-update"]


def fox():
    """A Firefox profile without its welcome."""
    folder = Path(tempfile.mkdtemp())
    names = "browser.preonboarding.enabled browser.aboutwelcome.enabled browser.shell.checkDefaultBrowser"
    names += " datareporting.policy.dataSubmissionEnabled browser.startup.homepage_override.once"
    (folder / "user.js").write_text("".join(f'user_pref("{n}", false);\n' for n in names.split()))
    return str(folder)


def fresh():
    return "--user-data-dir=" + tempfile.mkdtemp()


def win_details():
    """All that UI Automation says of the element with the keyboard."""
    from ctypes import byref, c_void_p

    from yeddin.infrastructure import win_fields as w

    e = c_void_p()
    w._call(fields._automation, w._GET_FOCUSED_ELEMENT, (c_void_p,), byref(e))
    names = {30003: "kind", 30009: "keyboard", 30040: "text", 30043: "value", 30046: "read-only", 30022: "offscreen"}
    names |= {30149: "edit pattern", 30119: "text2"}
    print(
        "    ",
        {n: fields._property(e, k) for k, n in names.items()},
        "text writable:",
        fields._text_is_writable(e),
        flush=True,
    )


def mac_details(tell=False):
    import ctypes

    from yeddin.infrastructure import mac, mac_fields

    ax = mac_fields._ax()
    ax.AXUIElementSetAttributeValue.argtypes = (ctypes.c_void_p,) * 3
    yes = ctypes.c_void_p.in_dll(ax, "kCFBooleanTrue")
    pid = mac.app_in_front()
    app = ax.AXUIElementCreateApplication(pid)
    name = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True).stdout.strip()
    print("     front", pid, name.rsplit("/", 1)[-1])
    if tell:
        print("     enhanced:", ax.AXUIElementSetAttributeValue(app, mac_fields._name("AXEnhancedUserInterface"), yes))


told = set()


if sys.platform == "win32":
    files = [Path(os.environ[v]) for v in ("ProgramFiles", "ProgramFiles(x86)")]

    def find(end):
        return next((str(f / end) for f in files if (f / end).exists()), end)

    browser("Firefox", [find("Mozilla Firefox/firefox.exe"), "-no-remote", "-profile", fox(), url])
elif sys.platform == "darwin":
    text = Path(tempfile.mkdtemp()) / "a.txt"
    text.write_text("words")
    browser("Chrome", ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", *CHROMIUM, fresh(), url])
    browser("Edge slow", ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", *CHROMIUM, fresh(), url])
    firefox = "/Applications/Firefox.app/Contents/MacOS/firefox"
    browser("Firefox", [firefox, "-no-remote", "-profile", fox(), url])
    text = Path(tempfile.mkdtemp()) / "a.txt"
    text.write_text("words")
else:
    subprocess.Popen(["openbox"])
    browser("Chrome", [shutil.which("google-chrome") or "google-chrome", *CHROMIUM, fresh(), url])
    browser("Firefox", [shutil.which("firefox") or "firefox", "-no-remote", "-profile", fox(), url])
os._exit(0)
