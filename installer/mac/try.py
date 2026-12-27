"""Installs Yeddin from its disk image and uses it the way people do: open it, press Start, close it, open it again,
quit. On a Mac that is nobody's.

    python installer/mac/try.py
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = "io.github.dalychouikh.yeddin"
IMAGE, APP = "/tmp/yeddin-image", "/Applications/Yeddin.app"  # noqa: S108


def run(*command: str) -> str:
    done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=90)  # noqa: S603
    return (done.stdout + done.stderr).strip()


def in_process(process: str, what: str) -> str:
    return run("/usr/bin/osascript", "-e", f'tell application "System Events" to tell process "{process}" to {what}')


def shown() -> bool:
    return in_process("Yeddin", 'exists window "Yeddin"') == "true"


def running() -> str:
    return run("/usr/bin/pgrep", "-f", f"{APP}/Contents/MacOS/Yeddin")


def check(what: str, condition: Callable[[], bool], seconds: float = 20) -> None:
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            print(in_process("Yeddin", "get entire contents"))
            raise SystemExit(f"NOT TRUE: {what}")
        time.sleep(0.3)
    print("ok:", what, flush=True)


def main() -> None:
    disk = next((ROOT / "dist").glob("*.dmg"))
    run("/usr/bin/hdiutil", "attach", "-nobrowse", "-mountpoint", IMAGE, str(disk))
    run("/usr/bin/ditto", f"{IMAGE}/Yeddin.app", APP)
    run("/usr/bin/hdiutil", "detach", IMAGE)
    check("it installs", Path(APP).exists)
    check("its signature is whole", lambda: "satisfies" in run("/usr/bin/codesign", "--verify", "--deep", "-vv", APP))

    run("/usr/bin/open", APP)
    check("the window opens", shown, 60)
    first = running()
    log = Path.home() / "Library/Application Support/Yeddin/logs/yeddin.log"
    check("it asks GitHub for the newest version", lambda: "GitHub answered (" in log.read_text(encoding="utf-8"), 60)
    in_process("Yeddin", 'click button "Start" of window "Yeddin"')
    asked = 'exists button "Allow" of window 1'
    check("Start makes macOS ask for the camera", lambda: in_process("UserNotificationCenter", asked) == "true")
    in_process("UserNotificationCenter", 'click (first button of window 1 whose name starts with "Don")')

    in_process("Yeddin", 'click (first button of window "Yeddin" whose subrole is "AXCloseButton")')
    check("closing hides the window", lambda: not shown())
    time.sleep(3)
    check("and Yeddin stays, in the menu bar", lambda: running() == first)
    run("/usr/bin/open", APP)
    check("opening it again shows the window", shown)
    check("of the same Yeddin", lambda: running() == first)
    run("/usr/bin/osascript", "-e", 'tell application "Yeddin" to quit')
    check("Quit ends it, and nothing of it is left", lambda: not running())

    # In System Settings, a language can be set for one app, or for all of them.
    for language, whose, start, leave in (
        ("fr", BUNDLE, "Démarrer", "Quitter Yeddin"),
        ("ar", "-g", "ابدأ", "إنهاء Yeddin"),
    ):
        said = Path(f"{APP}/Contents/Resources/{language}.lproj/InfoPlist.strings")
        check(f"macOS finds what to say when it asks for the camera, in {language}", said.exists)
        before = run("/usr/bin/defaults", "read", "-g", "AppleLanguages") if whose == "-g" else ""
        run("/usr/bin/defaults", "write", whose, "AppleLanguages", "-array", language)
        run("/usr/bin/open", APP)
        button = f'exists button "{start}" of window "Yeddin"'
        check("the window is in the Mac's language", lambda there=button: in_process("Yeddin", there) == "true", 60)
        lines = in_process("Yeddin", "get name of every menu item of menu 1 of menu bar item 2 of menu bar 1")
        check(f"and its menu: {lines}", lambda there=leave in lines: there)
        cross = '(first button of window "Yeddin" whose subrole is "AXCloseButton")'
        print("the window's cross is at", in_process("Yeddin", f"get position of {cross}"))
        run("/usr/bin/osascript", "-e", 'tell application "Yeddin" to quit')
        check("it ends", lambda: not running())
        if before:
            run("/usr/bin/defaults", "write", whose, "AppleLanguages", before)
        else:
            run("/usr/bin/defaults", "delete", whose, "AppleLanguages")


if __name__ == "__main__":
    main()
