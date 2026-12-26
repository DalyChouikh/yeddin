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
IDS = "input textarea editable textbox readonly button page".split()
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
    for wait in (0.12, 0.6):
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


def mac_details():
    import ctypes

    from yeddin.infrastructure import mac, mac_fields

    ax = mac_fields._ax()
    ax.AXIsProcessTrusted.restype = ctypes.c_bool
    ax.AXUIElementCreateApplication.argtypes, ax.AXUIElementCreateApplication.restype = (ctypes.c_int,), ctypes.c_void_p
    ax.AXUIElementSetAttributeValue.argtypes = (ctypes.c_void_p,) * 3
    yes = ctypes.c_void_p.in_dll(ax, "kCFBooleanTrue")
    space = mac.send(mac.cocoa_class("NSWorkspace"), "sharedWorkspace")
    pid = mac.send(mac.send(space, "frontmostApplication"), "processIdentifier", returns=ctypes.c_int)
    app = ax.AXUIElementCreateApplication(pid)
    print("     trusted", ax.AXIsProcessTrusted(), "front", pid)
    for name in (None, "AXManualAccessibility", "AXEnhancedUserInterface"):
        if name:
            print("     set", name, ax.AXUIElementSetAttributeValue(app, mac_fields._name(name), yes))
            time.sleep(0.6)
        out = ctypes.c_void_p()
        err = ax.AXUIElementCopyAttributeValue(app, mac_fields._name("AXFocusedUIElement"), ctypes.byref(out))
        role = fields._text(out.value, "AXRole") if out.value else None
        print("     app's focus:", err, role, flush=True)


if sys.platform == "win32":
    files = [Path(os.environ[v]) for v in ("ProgramFiles", "ProgramFiles(x86)")]

    def find(end):
        return next((str(f / end) for f in files if (f / end).exists()), end)

    browser("Chrome", [find("Google/Chrome/Application/chrome.exe"), *CHROMIUM, fresh(), url])
    if False:
        browser("Edge", [find("Microsoft/Edge/Application/msedge.exe"), *CHROMIUM, fresh(), url])
    browser("Firefox", [find("Mozilla Firefox/firefox.exe"), "-no-remote", "-profile", tempfile.mkdtemp(), url])
    subprocess.run(["taskkill", "/f", "/im", "chrome.exe"], capture_output=True)
    time.sleep(2)
    browser("Firefox", [find("Mozilla Firefox/firefox.exe"), "-no-remote", "-profile", tempfile.mkdtemp(), url])
    program("Notepad", ["notepad.exe"])
    program("Explorer", ["explorer.exe", "C:\\"])
    program("Console", ["conhost.exe", "cmd.exe"])
    said = Path(tempfile.mkdtemp()) / "said"
    script = f"""
Add-Type -AssemblyName System.Windows.Forms; $f = New-Object Windows.Forms.Form; $f.TopMost = $true; $n = @()
foreach ($k in 'TextBox','ReadOnlyTextBox','RichTextBox','ReadOnlyRichTextBox','ComboBox','ListCombo','Button') {{
  $c = New-Object ("Windows.Forms." + ($k -replace 'ReadOnly','' -replace 'ListCombo','ComboBox')); $c.Name = $k
  if ($k -like 'ReadOnly*') {{ $c.ReadOnly = $true }}; if ($k -eq 'ListCombo') {{ $c.DropDownStyle = 'DropDownList' }}
  $c.Height = 24; $c.Top = 28 * $n.Count; $f.Controls.Add($c); $n += $c }}
$script:i = 0; $t = New-Object Windows.Forms.Timer; $t.Interval = 2500
$t.add_Tick({{ if ($script:i -ge $n.Count) {{ $f.Close(); return }}; $f.Activate(); $n[$script:i].Focus()
  [IO.File]::WriteAllText('{said}', $n[$script:i].Name); $script:i++ }})
$f.add_Shown({{ $t.Start() }}); $f.ShowDialog()"""
    process = subprocess.Popen(["powershell", "-STA", "-Command", script], stdout=subprocess.DEVNULL)
    print("Windows Forms")
    last = ""
    while process.poll() is None:
        now = said.read_text() if said.exists() else ""
        if now and now != last:
            last = now
            ask(now)
        time.sleep(0.02)
elif sys.platform == "darwin":
    text = Path(tempfile.mkdtemp()) / "a.txt"
    text.write_text("words")
    program("TextEdit", ["open", "-a", "TextEdit", str(text)])
    browser("Chrome", ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", *CHROMIUM, fresh(), url])
    browser("Edge", ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", *CHROMIUM, fresh(), url])
    firefox = "/Applications/Firefox.app/Contents/MacOS/firefox"
    browser("Firefox", [firefox, "-no-remote", "-profile", tempfile.mkdtemp(), url])
    browser("Safari", ["open", "-a", "Safari", url])
    text = Path(tempfile.mkdtemp()) / "a.txt"
    text.write_text("words")
    program("TextEdit", ["open", "-a", "TextEdit", str(text)])
else:
    subprocess.Popen(["openbox"])
    browser("Chrome", [shutil.which("google-chrome") or "google-chrome", *CHROMIUM, fresh(), url])
    browser("Firefox", [shutil.which("firefox") or "firefox", "-no-remote", "-profile", tempfile.mkdtemp(), url])
os._exit(0)
