# ruff: noqa
"""What is left of a slow line for others while Yeddin downloads: python line.py VARIANT SECONDS

now: as in Yeddin; window:N: at most N bytes on their way; share:X: that share of what the line gives; none: nobody.
"""

import http.client, json, socket, ssl, statistics, sys, tempfile, threading, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from yeddin.infrastructure.model_store import PARAKEET, PausedError, _download_rest

VARIANT, SECONDS = sys.argv[1], float(sys.argv[2])
BIG = PARAKEET[3]
PAGES = (
    "https://www.google.com/generate_204",
    "https://github.com/robots.txt",
    "https://www.wikipedia.org/robots.txt",
    "https://www.cloudflare.com/robots.txt",
)
end = time.monotonic() + SECONDS
got = [0]


def limited(window):
    def connect(address, timeout=None, source=None, **_):
        for family, kind, proto, _, where in socket.getaddrinfo(*address, 0, socket.SOCK_STREAM):
            s = socket.socket(family, kind, proto)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, window)
                s.settimeout(timeout)
                s.connect(where)
                return s
            except OSError:
                s.close()
        raise OSError("no way there")

    class Connection(http.client.HTTPSConnection):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._create_connection = connect

    class Handler(urllib.request.HTTPSHandler):
        def https_open(self, request):
            return self.do_open(Connection, request, context=ssl.create_default_context())

    return urllib.request.build_opener(Handler)


def download():
    kind, _, value = VARIANT.partition(":")
    if kind == "none":
        return
    if kind == "now":

        def progress(done, total):
            got[0] = done
            if time.monotonic() > end:
                raise PausedError

        try:
            _download_rest(BIG, Path(tempfile.mkdtemp()) / "part", progress, 30.0)
        except PausedError:
            pass
        return
    opener = limited(int(value) if kind == "window" else 131072)
    with opener.open(BIG.url, timeout=30) as r:
        begin, best, since, before = time.monotonic(), 0.0, time.monotonic(), 0
        share = float(value) if kind == "share" else 0
        while time.monotonic() < end and (chunk := r.read(1 << 14)):
            got[0] += len(chunk)
            if share:
                now = time.monotonic()
                if now - since >= 1:
                    best = max(best * 0.98, (got[0] - before) / (now - since))
                    since, before = now, got[0]
                if best:
                    time.sleep(min(len(chunk) / (best * share), 0.5))


def visit(url, found):
    begin = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            r.read()
        found.append(time.monotonic() - begin)
    except Exception as e:
        found.append(99.0)


threading.Thread(target=download, daemon=True).start()
time.sleep(4)
found, visits, n = [], [], 0
while time.monotonic() < end - 3:
    t = threading.Thread(target=visit, args=(PAGES[n % len(PAGES)], found), daemon=True)
    t.start()
    visits.append(t)
    n += 1
    time.sleep(0.7)
for t in visits:
    t.join(max(end + 12 - time.monotonic(), 0))
ok = [f for f in found if f < 90]
print(
    json.dumps(
        {
            "variant": VARIANT,
            "Mbit/s": round(got[0] * 8 / 1e6 / SECONDS, 2),
            "visits": n,
            "failed or never": n - len(ok),
            "median s": round(statistics.median(ok), 2) if ok else None,
            "worst s": round(max(ok), 2) if ok else None,
        }
    ),
    flush=True,
)
