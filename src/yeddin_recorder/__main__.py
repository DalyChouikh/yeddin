"""``python -m yeddin_recorder``: the window. ``--self-test FOLDER``: a whole session with a simulated person."""

from __future__ import annotations

import argparse
import io
import logging
import os
import sys
from pathlib import Path

from yeddin_recorder import NAME, __version__

log = logging.getLogger("yeddin_recorder")


def _log_to_memory() -> io.StringIO:
    """The log stays in memory: it is written down only when something breaks that its user should tell us about."""
    os.environ.setdefault("GLOG_minloglevel", "2")  # before MediaPipe is imported
    text = io.StringIO()
    handlers: list[logging.Handler] = [logging.StreamHandler(text)]
    if sys.stderr is not None:  # the packaged program has none
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    return text


def _leave_nothing() -> None:
    """Qt keeps what it has compiled for the next time, in a folder of the program's own. There is no next time."""
    os.environ["QSG_RHI_DISABLE_DISK_CACHE"] = os.environ["QML_DISABLE_DISK_CACHE"] = "1"


def run_window(text: io.StringIO) -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from yeddin.ui.app import ICON, prepare
    from yeddin.ui.language import language_for, wanted_languages
    from yeddin_recorder.window import Interface, Recorder
    from yeddin_recorder.words import learn

    prepare()
    app = QApplication(sys.argv[:1])
    app.setApplicationName(NAME)
    app.setWindowIcon(QIcon(str(ICON)))
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    learn()
    interface = Interface(Recorder(language_for("", wanted_languages()), log_text=text.getvalue))
    code = app.exec()
    if not interface.close():
        os._exit(code)  # the camera doesn't answer: end without it, or it would stay on
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="yeddin_recorder", description="Records the points of a hand for Yeddin.")
    parser.add_argument("--self-test", type=Path, metavar="FOLDER", help="a session without a camera, with pictures")
    args = parser.parse_args(argv)
    text = _log_to_memory()
    _leave_nothing()
    log.info("%s %s", NAME, __version__)
    if args.self_test is not None:
        from yeddin_recorder.self_test import run_self_test

        return run_self_test(args.self_test)
    return run_window(text)


if __name__ == "__main__":
    sys.exit(main())
