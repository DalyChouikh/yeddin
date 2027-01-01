"""Notices a presentation that starts or ends, while the camera runs and somebody wants to know."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal, Slot

from yeddin.application.presentation import is_presentation, is_presenter_view
from yeddin.bootstrap import build_front
from yeddin.domain.ports import WindowInFront
from yeddin.ui.backend import Backend

log = logging.getLogger(__name__)

_LOOK_EVERY_S = 0.7


class _Watcher(QObject):
    """Asks which window is in front, from a thread of Python's that is left behind if the system doesn't answer."""

    seen = Signal(bool, bool)  # whether a presentation runs, and whether its audience sees this screen (and our light)

    def __init__(self, build: Callable[[], WindowInFront]) -> None:
        super().__init__()
        self._build = build
        self._ending = threading.Event()
        self._thread = threading.Thread(target=self._run, name="presentation", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def end(self) -> None:
        self._ending.set()

    def _run(self) -> None:
        try:
            front = self._build()
        except OSError as exc:
            log.info("Presentations can't be noticed: %s", exc)
            return
        try:
            last = False, False
            while not self._ending.wait(_LOOK_EVERY_S):
                window = front.look()
                runs = is_presentation(window)
                here = runs and window is not None and window.full_screen and not is_presenter_view(window)
                now = runs, here and front.see_through
                if now != last and not self._ending.is_set():
                    last = now
                    self.seen.emit(*now)
        except Exception:
            log.exception("Presentations can't be noticed any more")
        finally:
            front.close()


class Presenting(QObject):
    """Tells the backend; ``changed`` when ``on_this_screen`` does."""

    changed = Signal()

    def __init__(self, backend: Backend, build: Callable[[], WindowInFront] = build_front) -> None:
        super().__init__(backend)
        self._backend, self._build = backend, build
        self._watcher: _Watcher | None = None
        self.on_this_screen = False
        for signal in (backend.phaseChanged, backend.optionsChanged, backend.practiceChanged):
            signal.connect(self._refresh)
        self._refresh()

    @Slot()
    def _refresh(self) -> None:
        settings = self._backend.settings
        matters = settings.control.swipes_for == "auto" or settings.interface.spotlight
        if self._backend.live and self._backend.practice is None and matters:
            if self._watcher is None:
                self._watcher = _Watcher(self._build)
                self._watcher.seen.connect(self._on_seen)
                self._watcher.start()
        else:
            self.end()

    def end(self) -> None:
        if (watcher := self._watcher) is None:
            return
        self._watcher = None
        watcher.seen.disconnect(self._on_seen)
        watcher.end()
        self._on_seen(False, False)

    @Slot(bool, bool)
    def _on_seen(self, runs: bool, on_this_screen: bool) -> None:
        if runs != self._backend.presenting:
            log.info("A presentation %s", "is running" if runs else "has ended")
            self._backend.presents(runs)
        if on_this_screen != self.on_this_screen:
            self.on_this_screen = on_this_screen
            self.changed.emit()
