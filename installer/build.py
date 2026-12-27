"""Builds Yeddin for people who don't have Python.

    python installer/build.py              # dist/Yeddin (dist/Yeddin.app on a Mac), checked by starting it
    python installer/build.py --package    # and the files to download, for the system it runs on

Needs requirements-build.txt. The Windows setup also needs Inno Setup 6 (iscc). On Linux, OpenCV brings a Qt of its own
for windows Yeddin never opens; build with opencv-contrib-python-headless in its place.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from importlib.metadata import distributions
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BUILD, DIST = ROOT / "build", ROOT / "dist"
sys.path.insert(0, str(ROOT / "src"))

from yeddin import APP_NAME, __version__  # noqa: E402
from yeddin.infrastructure.model_store import HAND_LANDMARKER, ensure_model  # noqa: E402

#: What ends up in the folder, by distribution name.
_SHIPPED = {
    "mediapipe", "numpy", "opencv-contrib-python", "opencv-contrib-python-headless", "pyside6-essentials", "shiboken6",
    "pywhispercpp", "sherpa_onnx", "miniaudio", "cffi", "pycparser", "platformdirs", "tqdm",
    "requests", "urllib3", "certifi", "idna", "charset-normalizer",
}  # fmt: skip
#: Mean difference of a small self-test picture from its reference. Another moment of the animations gives 1 to 3.
MOST_DIFFERENT = 8.0
_LICENCE_NAMES = ("license", "licence", "copying", "notice")
#: MediaPipe tells Google each time it ran: its version, the system, for how long, how many pictures and how fast. There
#: is no option against it. Yeddin promises that nothing leaves the computer, so its copy gets an address that isn't
#: one: every system refuses it before a connection is made, and at once. Both have to be equally long.
_REPORTS_TO, _NOWHERE = b"https://play.googleapis.com/log", b"off://yeddin-sends-it-to-nobody"
#: The ONNX Runtime that Microsoft publishes for Windows reports to Microsoft, through Windows, under this group
#: (4f50731a-89cf-4782-b3e0-dce8c90476ba). The one that comes with sherpa-onnx is built without it.
_TELEMETRY_GROUP = bytes.fromhex("1a73504fcf898247b3e0dce8c90476ba")


def licences() -> None:
    """Yeddin's licence, and those of everything else the folder contains, as their terms ask."""
    target = BUILD / "licenses"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for dist in distributions():
        name = (dist.metadata["Name"] or "").lower()
        if name not in _SHIPPED:
            continue
        for file in dist.files or ():
            if file.name.lower().startswith(_LICENCE_NAMES) and (path := Path(str(dist.locate_file(file)))).is_file():
                folder = target / name
                folder.mkdir(exist_ok=True)
                shutil.copyfile(path, folder / "-".join(file.parts[-2:]))
    if (python := Path(sys.base_prefix, "LICENSE.txt")).is_file():
        shutil.copyfile(python, target / "python.txt")
    shutil.copytree(ROOT / "installer" / "licenses", target, dirs_exist_ok=True)
    shutil.copyfile(ROOT / "installer" / "THIRD_PARTY.md", target / "THIRD_PARTY.md")
    shutil.copyfile(ROOT / "LICENSE.md", target / "Yeddin.md")


def without_reports() -> None:
    """A copy of MediaPipe's library that reports to nobody, for yeddin.spec."""
    import mediapipe

    folder = BUILD / "mediapipe"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    [library] = (Path(mediapipe.__file__).parent / "tasks" / "c").glob("libmediapipe.*")
    content = library.read_bytes()
    if content.count(_REPORTS_TO) != 1 or len(_REPORTS_TO) != len(_NOWHERE):
        raise SystemExit(f"{library.name} has changed: find out where it sends its reports now (see _REPORTS_TO)")
    (folder / library.name).write_bytes(content.replace(_REPORTS_TO, _NOWHERE))


def check_no_reports() -> None:
    """Nothing in what people get may know where to."""
    for file in app().rglob("*"):
        content = file.read_bytes() if file.is_file() else b""
        if b"play.googleapis.com" in content or _TELEMETRY_GROUP in content:
            raise SystemExit(f"{file} would report to Google or Microsoft")


def version_file() -> None:
    """What Windows shows in the properties of the .exe."""
    numbers = ", ".join([*__version__.split("-")[0].split("."), "0"])
    strings = {
        "FileDescription": APP_NAME, "ProductName": APP_NAME, "FileVersion": __version__,
        "ProductVersion": __version__, "OriginalFilename": f"{APP_NAME}.exe",
        "CompanyName": "Mohamed Ali CHOUIKH", "LegalCopyright": "Mohamed Ali CHOUIKH. Free to use.",
    }  # fmt: skip
    table = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
    (BUILD / "version.txt").write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers=({numbers}), prodvers=({numbers})), kids=["
        f"StringFileInfo([StringTable('040904B0', [{table}])]), "
        "VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n",
        encoding="utf-8",
    )


def mac_icon() -> None:
    """An .icns of every size a Mac asks for, with the tools a Mac has."""
    folder = BUILD / "yeddin.iconset"
    folder.mkdir(exist_ok=True)
    source = str(ROOT / "src" / "yeddin" / "ui" / "assets" / "icon.png")
    for size in (16, 32, 128, 256, 512):
        for scale, suffix in ((1, ""), (2, "@2x")):
            pixels, name = str(size * scale), folder / f"icon_{size}x{size}{suffix}.png"
            _run("sips", "-z", pixels, pixels, source, "--out", str(name), quiet=True)
    _run("iconutil", "-c", "icns", str(folder), "-o", str(BUILD / "yeddin.icns"))


def _run(*command: str, quiet: bool = False) -> None:
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL if quiet else None)  # noqa: S603


def app() -> Path:
    """What people get: a folder, or on a Mac the app itself."""
    return DIST / (f"{APP_NAME}.app" if sys.platform == "darwin" else APP_NAME)


def executable() -> Path:
    inside = {"win32": f"{APP_NAME}.exe", "darwin": f"Contents/MacOS/{APP_NAME}"}
    return app() / inside.get(sys.platform, APP_NAME)


def self_test() -> None:
    """Starts the app without a camera, and compares its pictures with those in installer/reference: a missing plugin
    or a shader the graphics card refuses often shows as a black window, not as an error."""
    folder = BUILD / "self-test"
    shutil.rmtree(folder, ignore_errors=True)
    try:
        ended = subprocess.run([executable(), "--self-test", str(folder)], check=False, timeout=120)  # noqa: S603
        code: int | str = ended.returncode
    except subprocess.TimeoutExpired:
        code = "no end at all: it hangs"
    for name in ("steps", "stuck", "result"):
        if (file := folder / f"{name}.txt").is_file() and (text := file.read_text(encoding="utf-8").strip()):
            print(f"--- {name}\n{text}", flush=True)
    if code:
        raise SystemExit(f"The packaged app's self-test ended with {code}")
    for reference in sorted((ROOT / "installer" / "reference").glob("*.png")):
        want, got = cv2.imread(str(reference)), cv2.imread(str(folder / reference.name))
        if want is None or got is None:
            raise SystemExit(f"{reference.name} can't be read")
        small = cv2.resize(got, (want.shape[1], want.shape[0]), interpolation=cv2.INTER_AREA)
        off = float(np.abs(small.astype(float) - want.astype(float)).mean())
        print(f"{reference.name}: {got.shape[1]}x{got.shape[0]}, {off:.1f} of 255 away from the reference", flush=True)
        if off > MOST_DIFFERENT:
            raise SystemExit(f"{reference.name} doesn't look as it should")


def windows_package() -> list[Path]:
    name = f"{APP_NAME}-{__version__}-windows-x64"
    made = [Path(shutil.make_archive(str(DIST / name), "zip", DIST, APP_NAME))]
    iscc = shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    _run(iscc, "/Qp", f"/DVersion={__version__}", f"/O{DIST}", str(ROOT / "installer" / "yeddin.iss"))
    made.append(DIST / f"{APP_NAME}-{__version__}-setup.exe")
    return made + store_package()


def store_package() -> list[Path]:
    """What the Microsoft Store takes. It is unsigned, because the Store signs it, so it can't be installed as it is."""
    kits = Path(r"C:\Program Files (x86)\Windows Kits\10\bin").glob("10.*/x64/makeappx.exe")
    kit = max(kits, key=lambda p: [int(n) for n in p.parts[-3].split(".")], default=None)
    if kit is None:
        print("No package for the Microsoft Store: that needs the Windows SDK")
        return []
    files, root, pictures = ROOT / "installer" / "store", BUILD / "store", BUILD / "store-pictures"
    for folder in (root, pictures):
        shutil.rmtree(folder, ignore_errors=True)
    names = json.loads((files / "identity.json").read_text(encoding="utf-8"))
    names["VERSION"] = __version__.split("-")[0] + ".0"  # the Store keeps the last number for itself
    manifest = (files / "AppxManifest.xml").read_text(encoding="utf-8")
    for name, value in names.items():
        manifest = manifest.replace(f"@{name}@", value)

    store_icons(pictures / "Assets")
    (pictures / "AppxManifest.xml").write_text(manifest, encoding="utf-8")
    # An index of the sizes, from which Windows takes the one that suits the screen.
    makepri, settings = str(kit.with_name("makepri.exe")), str(BUILD / "store-pictures.xml")
    _run(makepri, "createconfig", "/cf", settings, "/dq", "en-US", "/pv", "10.0.0", "/o", quiet=True)
    index = str(pictures / "resources.pri")
    _run(makepri, "new", "/pr", str(pictures), "/cf", settings, "/of", index, "/o", quiet=True)

    shutil.copytree(app(), root)
    shutil.copytree(pictures, root, dirs_exist_ok=True)
    made = DIST / f"{APP_NAME}-{__version__}-store.msix"
    _run(str(kit), "pack", "/d", str(root), "/p", str(made), "/o", quiet=True)
    return [made]


def store_icons(folder: Path) -> None:
    """The icon in the sizes Windows asks for: whole in the taskbar and lists, with room around it as a tile."""
    folder.mkdir(parents=True)
    source = cv2.imread(str(ROOT / "src" / "yeddin" / "ui" / "assets" / "icon.png"), cv2.IMREAD_UNCHANGED)
    if source is None:
        raise SystemExit("icon.png can't be read")
    colour = source.astype(np.float32)
    colour[..., :3] *= colour[..., 3:] / 255  # or the corners' hidden colour would show in smaller sizes

    def write(name: str, size: int, share: float = 1.0) -> None:
        inner = round(size * share)
        small = cv2.resize(colour, (inner, inner), interpolation=cv2.INTER_AREA)
        small[..., :3] /= np.maximum(small[..., 3:], 1) / 255
        picture = np.zeros((size, size, 4), np.uint8)
        start = (size - inner) // 2
        picture[start : start + inner, start : start + inner] = np.clip(small.round(), 0, 255)
        cv2.imwrite(str(folder / f"{name}.png"), picture)

    for scale in (100, 125, 150, 200, 400):
        write(f"StoreLogo.scale-{scale}", (50 * scale + 50) // 100)
        write(f"Square44x44Logo.scale-{scale}", (44 * scale + 50) // 100)
        write(f"Square150x150Logo.scale-{scale}", (150 * scale + 50) // 100, share=0.66)
    for size in (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 256):
        for form in ("", "_altform-unplated", "_altform-lightunplated"):  # without a coloured square behind it
            write(f"Square44x44Logo.targetsize-{size}{form}", size)


def linux_package() -> list[Path]:
    """A .deb for Debian, Ubuntu and what comes from them, and an archive for every other system."""
    archive = shutil.make_archive(str(DIST / f"{APP_NAME}-{__version__}-linux-x64"), "gztar", DIST, APP_NAME)
    files, root = ROOT / "installer" / "linux", BUILD / "deb"
    shutil.rmtree(root, ignore_errors=True)
    shutil.copytree(app(), root / "opt" / "yeddin", symlinks=True)
    places = {
        "yeddin.desktop": "usr/share/applications/yeddin.desktop",
        "70-yeddin.rules": "usr/lib/udev/rules.d/70-yeddin.rules",
        "modules.conf": "usr/lib/modules-load.d/yeddin.conf",
        "postinst": "DEBIAN/postinst",
        "postrm": "DEBIAN/postrm",
    }
    for name, place in places.items():
        (root / place).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(files / name, root / place)
        (root / place).chmod(0o755 if place.startswith("DEBIAN") else 0o644)
    terms = root / "usr/share/doc/yeddin/copyright"
    terms.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "LICENSE.md", terms)
    icon = root / "usr/share/icons/hicolor/512x512/apps/yeddin.png"
    icon.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "src" / "yeddin" / "ui" / "assets" / "icon.png", icon)
    (root / "usr" / "bin").mkdir()
    (root / "usr" / "bin" / "yeddin").symlink_to("/opt/yeddin/Yeddin")
    size = sum(p.lstat().st_size for p in root.rglob("*") if p.is_file()) // 1024
    control = (files / "control").read_text(encoding="utf-8")
    # In Debian's order, 1.1.0~beta.1 comes before 1.1.0, so the finished version replaces it.
    control = control.replace("@VERSION@", __version__.replace("-", "~")).replace("@SIZE@", str(size))
    (root / "DEBIAN" / "control").write_text(control, encoding="utf-8", newline="\n")
    deb = DIST / f"{APP_NAME}-{__version__}-linux-x64.deb"
    _run("dpkg-deb", "--root-owner-group", "-Zxz", "-z4", "--build", str(root), str(deb), quiet=True)
    return [deb, Path(archive)]


def mac_package() -> list[Path]:
    """A disk image with the app and a way into the Applications folder."""
    folder, image = BUILD / "dmg", DIST / f"{APP_NAME}-{__version__}-macos-arm64.dmg"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    _run("ditto", str(app()), str(folder / app().name))  # keeps the signature
    (folder / "Applications").symlink_to("/Applications")
    command = ("hdiutil", "create", "-volname", APP_NAME, "-srcfolder", str(folder), "-ov", "-format", "UDZO")
    for attempt in range(5):  # it fails with "resource busy" now and then
        try:
            _run(*command, str(image), quiet=True)
            break
        except subprocess.CalledProcessError:
            if attempt == 4:
                raise
            time.sleep(5)
    return [image]


def package() -> list[Path]:
    return {"win32": windows_package, "darwin": mac_package}.get(sys.platform, linux_package)()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--package", action="store_true", help="also make the files to download")
    args = parser.parse_args()
    if (Path(cv2.__file__).parent / "qt").exists():
        raise SystemExit("Build with opencv-contrib-python-headless in place of opencv-contrib-python (see above)")
    BUILD.mkdir(exist_ok=True)
    ensure_model(HAND_LANDMARKER, BUILD)
    licences()
    without_reports()
    if sys.platform == "win32":
        version_file()
    if sys.platform == "darwin":
        mac_icon()
    spec = str(ROOT / "installer" / "yeddin.spec")
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", spec], check=True, cwd=ROOT
    )
    size = sum(p.stat().st_size for p in app().rglob("*") if p.is_file() and not p.is_symlink())
    print(f"{app()}: {size / 1e6:.0f} MB")
    check_no_reports()
    self_test()
    print("The packaged app starts, tracks and draws.")
    for made in package() if args.package else ():
        print(f"{made.name}: {made.stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
