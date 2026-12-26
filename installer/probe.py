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
    QTimer.singleShot(1000, lambda: tray.showMessage(text, "Click here to get it.", tray.icon(), 8000))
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


def press(*keys: int) -> None:
    for key in keys:
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
    for key in reversed(keys):
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def picture(name: str) -> None:
    screen = QApplication.primaryScreen()
    area = screen.geometry()
    image = screen.grabWindow(0, area.width() - 420, 0, 420, area.height()).toImage()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG", 60)
    text = base64.b64encode(buffer.data().data()).decode()
    print("NAME", name)
    for i in range(0, len(text), 4000):
        print("PICTURE", text[i : i + 4000], flush=True)


def quiet() -> int:
    state = ctypes.c_int()
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return state.value


def look(name: str, command: list[str], close: str = "") -> None:
    print(f"===== {name}, state {quiet()} (5 is: shown)", flush=True)
    process = subprocess.Popen(command)  # noqa: S603
    time.sleep(4)
    if close:  # its first notification comes when its window is closed
        for _ in range(20):
            window = ctypes.windll.user32.FindWindowW(None, close)
            if window:
                time.sleep(3)
                ctypes.windll.user32.PostMessageW(window, 0x10, 0, 0)
                break
            time.sleep(1)
        print("window:", window)
        time.sleep(3)
    picture(name + "-banner")
    press(0x5B, 0x4E)  # Windows+N opens the notification centre
    time.sleep(3)
    picture(name + "-centre")
    press(0x1B)
    time.sleep(1)
    records()
    process.kill()
    process.wait()


if __name__ == "__main__":
    if sys.argv[1:2] == ["show"]:
        show(sys.argv[2], own=sys.argv[3] == "own")
        sys.exit()
    app = QApplication(sys.argv[:1])
    press(0x5B, 0x4E)  # the switch for Do not disturb has the focus there
    time.sleep(4)
    press(0x20)
    time.sleep(2)
    picture("switch")
    press(0x1B)
    time.sleep(2)
    look("app", [str(Path(os.environ["LOCALAPPDATA"], "Programs/Yeddin/Yeddin.exe"))], close="Yeddin")
    look("python", [sys.executable, __file__, "show", "Plain 97.0.0 is out", "plain"])
    look("named", [sys.executable, __file__, "show", "Named 96.0.0 is out", "own"])
