# ruff: noqa
"""Another program on the same Windows: how quickly does Windows still answer? python probe.py OUT PID"""

import ctypes, json, sys, threading, time, urllib.request
import psutil

out = open(sys.argv[1], "a", buffering=1)
yeddin = psutil.Process(int(sys.argv[2]))
u = ctypes.WinDLL("user32")
u.FindWindowW.restype = ctypes.c_void_p
u.SendMessageTimeoutW.argtypes = (
    ctypes.c_void_p,
    ctypes.c_uint,
    ctypes.c_size_t,
    ctypes.c_ssize_t,
    ctypes.c_uint,
    ctypes.c_uint,
    ctypes.c_void_p,
)
tray = u.FindWindowW("Shell_TrayWnd", None)
late, shell, web = [], [], []


def timer():
    ctypes.WinDLL("winmm").timeBeginPeriod(1)
    while True:
        t = time.perf_counter()
        time.sleep(0.005)
        late.append(time.perf_counter() - t - 0.005)


def ask():
    r = ctypes.c_size_t()
    while True:
        t = time.perf_counter()
        ok = u.SendMessageTimeoutW(tray, 0, 0, 0, 2, 5000, ctypes.byref(r))
        shell.append(time.perf_counter() - t if ok else 9.0)
        time.sleep(0.05)


def visit():
    pages = ("https://www.google.com/generate_204", "https://www.wikipedia.org/robots.txt")
    n = 0
    while True:
        t = time.perf_counter()
        try:
            urllib.request.urlopen(pages[n % 2], timeout=10).read()
            web.append(time.perf_counter() - t)
        except Exception:
            web.append(99.0)
        n += 1
        time.sleep(0.3)


for f in (timer, ask, visit):
    threading.Thread(target=f, daemon=True).start()
names = ("MsMpEng.exe", "explorer.exe", "System", "dwm.exe")
others = {p.info["name"]: p for p in psutil.process_iter(["name"]) if p.info["name"] in names}
for p in (yeddin, *others.values()):
    try:
        p.cpu_percent()
    except psutil.Error:
        pass
psutil.cpu_percent()
disk = psutil.disk_io_counters()
net = psutil.net_io_counters()
while True:
    time.sleep(2)
    row = {"t": time.time()}
    for name, values in (("late ms", late), ("shell ms", shell), ("web ms", web)):
        now, values[:] = sorted(values), []
        row[name] = [round(now[len(now) // 2] * 1000, 1), round(now[-1] * 1000, 1)] if now else None
    row["cpu %"] = psutil.cpu_percent()
    for name, p in {"yeddin": yeddin, **others}.items():
        try:
            row[f"cpu {name}"] = round(p.cpu_percent() / psutil.cpu_count(), 1)
        except psutil.Error:
            pass
    m = psutil.virtual_memory()
    row["free MB"] = m.available >> 20
    try:
        row["yeddin MB"] = yeddin.memory_info().private >> 20
        row["yeddin handles"] = yeddin.num_handles()
        row["yeddin threads"] = yeddin.num_threads()
        row["yeddin connections"] = [c.status for c in yeddin.net_connections()]
    except psutil.Error:
        break
    row["all connections"] = len(psutil.net_connections())
    d, disk = disk, psutil.disk_io_counters()
    row["disk MB/s"] = round((disk.write_bytes - d.write_bytes) / 2e6, 1)
    w, net = net, psutil.net_io_counters()
    row["net MB/s"] = round((net.bytes_recv - w.bytes_recv) / 2e6, 1)
    out.write(json.dumps(row) + "\n")
