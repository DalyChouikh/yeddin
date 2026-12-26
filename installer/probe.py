"""For one run on GitHub: how Windows names the notifications of the installed app, of Python, and of Python with a name
of its own. Prints Windows' records and a picture of the corner where they show."""

import base64
import ctypes
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "src/yeddin/ui/assets/icon.png"
OWN = "Yeddin.Source"


def show(text: str, own: bool) -> None:
    if own:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{OWN}") as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "Yeddin")
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(ICON))
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(OWN)
    app = QApplication(sys.argv[:1])
    tray = QSystemTrayIcon(QIcon(str(ICON)))
    tray.show()
    QTimer.singleShot(1500, lambda: tray.showMessage(text, "Click here to get it.", tray.icon(), 6000))
    QTimer.singleShot(20000, app.quit)
    app.exec()


def records() -> None:
    folder = Path(os.environ["LOCALAPPDATA"], "Microsoft/Windows/Notifications")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as copy:
        for file in folder.glob("wpndatabase.db*"):
            try:
                shutil.copy(file, copy)
            except OSError as exc:
                print("not copied:", file.name, exc)
        db = sqlite3.connect(Path(copy, "wpndatabase.db"))
        try:
            for handler, name in db.execute("SELECT RecordId, PrimaryId FROM NotificationHandler").fetchall():
                words = ("python", "yeddin", "explorer.notification")
                sent = db.execute("SELECT Type, Payload FROM Notification WHERE HandlerId=?", (handler,)).fetchall()
                texts = [p if isinstance(p, str) else bytes(p or b"").decode("utf-8", "replace") for _, p in sent]
                if not any(w in name.lower() for w in words) and not any(".0.0" in t for t in texts):
                    continue
                assets = db.execute("SELECT AssetKey, AssetValue FROM HandlerAssets WHERE HandlerId=?", (handler,))
                print("sender:", name, "| assets:", assets.fetchall())
                for text in texts:
                    print("  sent:", text[:900].replace("\n", " "))
        except sqlite3.Error as exc:
            print("records:", exc, db.execute("SELECT name FROM sqlite_master").fetchall())
        db.close()


def look(title: str, command: list[str]) -> None:
    print(f"===== {title}", flush=True)
    process = subprocess.Popen(command)  # noqa: S603
    screen = QApplication.primaryScreen()
    area = screen.geometry()
    shots = []
    for _ in range(22):
        time.sleep(1)
        shots.append(screen.grabWindow(0, area.width() - 420, area.height() - 260, 420, 260).toImage())
        QApplication.processEvents()
    records()
    process.kill()
    process.wait()

    def differs(image) -> int:
        a, b = image.scaled(42, 26), shots[0].scaled(42, 26)
        return sum(a.pixel(x, y) != b.pixel(x, y) for x in range(42) for y in range(26))

    best = max(shots, key=differs)
    print("changed:", [differs(s) for s in shots])
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    best.save(buffer, "JPG", 70)
    text = base64.b64encode(buffer.data().data()).decode()
    for i in range(0, len(text), 4000):
        print("PICTURE", text[i : i + 4000], flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["show"]:
        show(sys.argv[2], own=sys.argv[3] == "own")
        sys.exit()
    app = QApplication(sys.argv[:1])
    state = ctypes.c_int()
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    print("notification state (5 is: shown):", state.value, sys.getwindowsversion())
    settings = Path(os.environ["LOCALAPPDATA"], "Yeddin/settings.json")
    settings.parent.mkdir(exist_ok=True)
    settings.write_text(f'{{"version": 1, "updates": {{"newest": "99.0.0", "asked": {time.time()}}}}}')
    look("the app", [str(ROOT / "dist/Yeddin/Yeddin.exe")])
    settings.write_text(f'{{"version": 1, "updates": {{"newest": "98.0.0", "asked": {time.time()}}}}}')
    look("yeddin from source", [sys.executable, "-m", "yeddin"])
    look("python", [sys.executable, __file__, "show", "Plain 97.0.0 is out", "plain"])
    look("python with a name", [sys.executable, __file__, "show", "Named 96.0.0 is out", "own"])
