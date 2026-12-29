# Builds the recorder's folder, for installer/recorder.py. Like yeddin.spec, without speech and without a microphone.
# ruff: noqa: F821 - PyInstaller defines Analysis, PYZ, EXE, COLLECT and SPECPATH
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
PACKAGE = ROOT / "src" / "yeddin_recorder"

a = Analysis(
    [str(ROOT / "installer" / "recorder_launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=collect_dynamic_libs("mediapipe"),
    datas=[
        *collect_data_files("yeddin", excludes=["**/*.frag", "**/*.vert"]),
        (str(PACKAGE / "qml"), "yeddin_recorder/qml"),
        (str(PACKAGE / "languages"), "yeddin_recorder/languages"),
        (str(ROOT / "build" / "hand_landmarker.task"), "yeddin/models"),
        (str(ROOT / "build" / "licenses"), "licenses"),
    ],
    hiddenimports=["mediapipe.tasks.c", "_cffi_backend"],
    runtime_hooks=[str(ROOT / "installer" / "without_matplotlib.py")],
    excludes=[
        "matplotlib", "PIL", "tkinter", "unittest", "pydoc", "PySide6.QtOpenGLWidgets", "PySide6.QtQuickWidgets",
        "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtPrintSupport",
        "sherpa_onnx", "miniaudio", "sounddevice", "_sounddevice_data",
    ],
)  # fmt: skip

# yeddin.spec says why. And no microphone.
_UNUSED = re.compile(
    r"opencv_videoio_ffmpeg|portaudio|opengl32sw|Qt6?(Quick(Controls2|Dialogs|Templates|Layouts|Particles|Effects|Timeline"
    r"|VectorImage|LocalStorage|Test)|QmlLocalStorage|LabsAnimation|Labs|Sql|Test|(OpenGL|Quick|Svg)Widgets|Designer|PrintSupport|Pdf|VirtualKeyboard)"
    r"|qml[/\\](Qt[/\\]|QtTest|QtNetwork|Assets|QtQuick[/\\](?!Shapes|Window|qmldir|plugins|libqtquick2|qtquick2))"
    r"|PySide6[/\\](Qt[/\\])?translations|plugins[/\\](sqldrivers|qmltooling|platforminputcontexts|designer|printsupport)",
    re.IGNORECASE,
)
a.binaries = [entry for entry in a.binaries if not _UNUSED.search(entry[0])]
a.datas = [entry for entry in a.datas if not _UNUSED.search(entry[0])]
# MediaPipe's library is the copy that installer/build.py makes, which reports to nobody.
_QUIET = {file.name: str(file) for file in (ROOT / "build" / "mediapipe").iterdir()}
a.binaries = [(name, _QUIET.get(Path(name).name, source), kind) for name, source, kind in a.binaries]

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    exclude_binaries=True,
    name="Yeddin recorder",
    icon=str(ROOT / "src" / "yeddin" / "ui" / "assets" / "yeddin.ico"),
    version=str(ROOT / "build" / "version.txt"),
    console=False,
    upx=False,
)
COLLECT(exe, a.binaries, a.datas, name="Yeddin recorder", upx=False)
