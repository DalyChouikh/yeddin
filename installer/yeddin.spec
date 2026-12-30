# Builds the app's folder: pyinstaller installer/yeddin.spec (or installer/build.py, which also prepares and checks).
# ruff: noqa: F821 - PyInstaller defines Analysis, PYZ, EXE, COLLECT, BUNDLE and SPECPATH
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
ASSETS = ROOT / "src" / "yeddin" / "ui" / "assets"
#: Voice typing's, for this system alone.
ENGINE = ROOT / "src" / "yeddin" / "infrastructure" / "native" / {
    "win32": "tinyasr.dll", "darwin": "libtinyasr.dylib"
}.get(sys.platform, "libtinyasr.so")  # fmt: skip

a = Analysis(
    [str(ROOT / "installer" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=[*collect_dynamic_libs("mediapipe"), (str(ENGINE), "yeddin/infrastructure/native")],
    datas=[
        *collect_data_files("yeddin", excludes=["**/*.frag", "**/*.vert", "infrastructure/native/*"]),
        (str(ROOT / "build" / "hand_landmarker.task"), "yeddin/models"),
        (str(ROOT / "build" / "licenses"), "licenses"),
    ],
    hiddenimports=["mediapipe.tasks.c", "_cffi_backend"],
    runtime_hooks=[str(ROOT / "installer" / "without_matplotlib.py")],
    excludes=[
        "matplotlib", "PIL", "tkinter", "unittest", "pydoc", "PySide6.QtOpenGLWidgets", "PySide6.QtQuickWidgets",
        "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtPrintSupport",
    ],
)  # fmt: skip

# Qt's hook takes every QML module there is; the interface imports QtQuick and QtQuick.Shapes. OpenCV's own copy of
# FFmpeg plays files, and Yeddin only opens cameras. MediaPipe brings a library for microphones, once more with ASIO,
# which isn't open source.
_UNUSED = re.compile(
    r"opencv_videoio_ffmpeg|portaudio\w*-asio|opengl32sw|Qt6?(Quick(Controls2|Dialogs|Templates|Layouts|Particles|Effects|Timeline"
    r"|VectorImage|LocalStorage|Test)|QmlLocalStorage|LabsAnimation|Labs|Sql|Test|(OpenGL|Quick|Svg)Widgets|Designer|PrintSupport|Pdf|VirtualKeyboard)"
    r"|qml[/\\](Qt[/\\]|QtTest|QtNetwork|Assets|QtQuick[/\\](?!Shapes|Window|qmldir|plugins|libqtquick2|qtquick2))"
    r"|PySide6[/\\](Qt[/\\])?translations|plugins[/\\](sqldrivers|qmltooling|platforminputcontexts|designer|printsupport)",
    re.IGNORECASE,
)
if sys.platform == "linux":
    # The system's own have to be used: its graphics driver needs them as new as it is, and they talk to the running
    # desktop. The build machine is older than any system Yeddin supports, so what is there is always enough.
    _UNUSED = re.compile(
        _UNUSED.pattern + r"|(^|/)lib(stdc\+\+|gcc_s|drm|gbm|wayland-\w+|X11|X11-xcb|Xext|Xtst|Xrandr|Xrender|Xi|Xau|Xdmcp"
        r"|xcb|xcb-glx|xcb-dri[23]|udev|systemd|dbus-1|glib-2\.0|gthread-2\.0|gio-2\.0|gobject-2\.0|gmodule-2\.0"
        r"|gtk-3|gdk-3|fontconfig|freetype|expat|EGL|GL|GLX|OpenGL|GLdispatch|z|zstd|selinux|mount|blkid|cap|bsd|md"
        # only for Qt's GTK dialogs, which Yeddin doesn't open
        r"|cairo|cairo-gobject|pango\w*-1\.0|atk-1\.0|atk-bridge-2\.0|atspi|gdk_pixbuf-2\.0|harfbuzz|graphite2|fribidi"
        r"|thai|datrie|pixman-1|epoxy|gcrypt|gpg-error|lz4|pcre2-8|Xcursor|Xfixes|Xinerama|Xdamage|Xcomposite)\.so"
        r"|plugins/(platformthemes/libqgtk3|egldeviceintegrations|platforms/libq(eglfs|linuxfb|vnc|minimal\w*|vkkhr))",
        re.IGNORECASE,
    )
a.binaries = [entry for entry in a.binaries if not _UNUSED.search(entry[0])]
a.datas = [entry for entry in a.datas if not _UNUSED.search(entry[0])]
if sys.platform == "darwin":  # what macOS says for Yeddin when it asks for the camera and the microphone
    a.datas += [
        (f"{words.parent.name}/{words.name}", str(words), "DATA")
        for words in (ROOT / "installer" / "mac").glob("*.lproj/*.strings")
    ]
# MediaPipe's library is the copy that installer/build.py made, which reports to nobody.
_QUIET = {file.name: str(file) for file in (ROOT / "build" / "mediapipe").iterdir()}
a.binaries = [(name, _QUIET.get(Path(name).name, source), kind) for name, source, kind in a.binaries]

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    exclude_binaries=True,
    name="Yeddin",
    icon=str(ROOT / "build" / "yeddin.icns" if sys.platform == "darwin" else ASSETS / "yeddin.ico"),
    version=str(ROOT / "build" / "version.txt") if (ROOT / "build" / "version.txt").exists() else None,
    console=False,
    upx=False,
)
folder = COLLECT(exe, a.binaries, a.datas, name="Yeddin", upx=False)
if sys.platform == "darwin":
    sys.path.insert(0, str(ROOT / "src"))
    from yeddin import __version__

    BUNDLE(
        folder,
        name="Yeddin.app",
        icon=str(ROOT / "build" / "yeddin.icns"),
        bundle_identifier="io.github.dalychouikh.yeddin",
        version=__version__.split("-")[0],
        info_plist={
            "NSCameraUsageDescription": "Yeddin follows your hand with the camera. The pictures never leave this Mac.",
            "NSMicrophoneUsageDescription": "Yeddin writes what you say. Your voice never leaves this Mac.",
            "CFBundleDevelopmentRegion": "en",
            "CFBundleLocalizations": ["en", "fr", "ar"],
            "LSMinimumSystemVersion": "15.0",  # OpenCV's
            "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHumanReadableCopyright": "Mohamed Ali CHOUIKH",
        },
    )
