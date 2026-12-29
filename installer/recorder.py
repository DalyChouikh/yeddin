"""Builds the recorder (docs/RECORDER.md): python installer/recorder.py

On Windows it makes the one file that people get, dist/Yeddin-recorder.exe, which needs Inno Setup 6. Anywhere else it
makes the folder, dist/Yeddin recorder, and stops there. Needs requirements-build.txt, like installer/build.py.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

from build import BUILD, DIST, ROOT, check_no_reports, licences, version_file, without_reports

from yeddin.infrastructure.model_store import HAND_LANDMARKER, ensure_model
from yeddin_recorder import NAME, __version__


def main() -> int:
    BUILD.mkdir(exist_ok=True)
    ensure_model(HAND_LANDMARKER, BUILD)
    licences()
    without_reports()
    version_file(NAME, __version__)
    spec = str(ROOT / "installer" / "recorder.spec")
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", spec]
    subprocess.run(command, check=True, cwd=ROOT)  # noqa: S603
    folder = DIST / NAME
    print(f"{folder}: {sum(p.stat().st_size for p in folder.rglob('*') if p.is_file()) / 1e6:.0f} MB")
    check_no_reports(folder)
    if sys.platform != "win32":
        return 0
    iscc = shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    setup = str(ROOT / "installer" / "recorder.iss")
    subprocess.run([iscc, "/Qp", f"/DVersion={__version__}", f"/O{DIST}", setup], check=True)  # noqa: S603
    made = DIST / "Yeddin-recorder.exe"
    print(f"{made.name}: {made.stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
