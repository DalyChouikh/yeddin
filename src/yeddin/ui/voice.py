"""The keyboard's microphone key: gets the speech model once, opens the microphone, and says how things stand.

    off -> asking -> loading -> off        the first time: may 264 MB be downloaded?
    off -> opening -> listening -> writing -> off

Nothing is downloaded unless the user agreed to it, and the microphone is only open while the key is lit.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from yeddin.application.voice_typing import Voice, VoiceTyping
from yeddin.bootstrap import Speech, build_speech
from yeddin.domain.ports import MicrophoneError
from yeddin.ui.access import with_microphone_access

log = logging.getLogger(__name__)

#: Whisper needs as much memory as its file is large, so it goes when it hasn't been used for a while.
_KEEP_MS = 5 * 60_000
_PROBLEM_MS = 6_000
_LOUD = 0.12  # the loudness of a voice near the microphone


class _GaveUpError(Exception):
    """The download was stopped by the user."""


class VoiceKey(QObject):
    changed = Signal()
    loudnessChanged = Signal()
    wrote = Signal(str)
    _ready = Signal(object, str)
    _moved = Signal(float)
    _told = Signal(str, str)
    _heard = Signal(float)

    def __init__(self, speech: Callable[[], Speech] = build_speech, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._speech = speech()
        self._state, self._problem, self._progress, self._loudness = "off", "", 0.0, 0.0
        self._typing: VoiceTyping | None = None
        self._language = ""
        self._wanted = threading.Event()  # the user still waits for what is being prepared
        self._forget = QTimer(self, interval=_KEEP_MS, singleShot=True)
        self._forget.timeout.connect(self._let_go)
        self._calm = QTimer(self, interval=_PROBLEM_MS, singleShot=True)
        self._calm.timeout.connect(self._say_nothing)
        self._ready.connect(self._on_ready)
        self._moved.connect(self._on_moved)
        self._told.connect(self._on_told)
        self._heard.connect(self._on_heard)

    state = Property(str, lambda self: self._state, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    progress = Property(float, lambda self: self._progress, notify=changed)
    loudness = Property(float, lambda self: self._loudness, notify=loudnessChanged)
    megabytes = Property(int, lambda self: round(self._speech.megabytes), constant=True)

    @property
    def possible(self) -> bool:
        """Whether this computer can do it at all."""
        return self._speech.possible

    def press(self, language: str) -> None:
        self._say_nothing()
        match self._state:
            case "off":
                self._language = language
                if self._typing is not None:
                    self._open()
                elif self._speech.is_there():
                    self._prepare("opening")
                else:
                    self._go("asking")
            case "asking":
                self._go("off")
            case "listening" if self._typing is not None:
                self._typing.stop()

    @Slot()
    def download(self) -> None:
        if self._state == "asking":
            self._progress = 0.0
            self._prepare("loading")

    @Slot()
    def drop(self) -> None:
        """The keyboard has gone. Nothing more is written; a download goes on, since it was asked for."""
        if self._typing is not None and self._state in ("listening", "writing"):
            self._typing.drop()
        elif self._state in ("asking", "opening"):
            self._wanted.clear()
            self._go("off")

    @Slot()
    def give_up(self) -> None:
        """Not now, or: stop the download."""
        self._wanted.clear()
        self._go("off")

    def end(self) -> None:
        self._wanted.clear()
        if self._typing is not None and not self._typing.end():
            log.warning("Whisper is still at work")
            return
        self._let_go()

    def _go(self, state: str, problem: str = "") -> None:
        self._state, self._problem = state, problem
        if problem:
            self._calm.start()
        self.changed.emit()

    def _prepare(self, state: str) -> None:
        self._forget.stop()
        self._wanted = wanted = threading.Event()
        wanted.set()
        self._go(state)
        threading.Thread(target=self._fetch, args=(wanted, state), name="speech model", daemon=True).start()

    def _fetch(self, wanted: threading.Event, state: str) -> None:
        def moved(done: int, total: int) -> None:
            if not wanted.is_set():
                raise _GaveUpError
            self._moved.emit(done / total if total else 0.0)

        try:
            typing = self._speech.build(
                moved,
                changed=lambda voice, problem: self._told.emit(voice.value, problem),
                wrote=self.wrote.emit,
                loudness=self._heard.emit,
            )
        except _GaveUpError:
            return
        except Exception as exc:
            log.warning("Voice typing isn't ready: %s", exc)
            if wanted.is_set():
                self._ready.emit(None, "No connection" if state == "loading" else "Voice typing doesn't start")
            return
        if wanted.is_set():
            self._ready.emit(typing, "")
        else:
            typing.close()

    @Slot(object, str)
    def _on_ready(self, typing: Any, problem: str) -> None:
        if typing is None:
            self._go("off", problem)
            return
        loaded = self._state == "loading"
        self._typing = typing
        self._forget.start()
        if loaded:  # nobody expects the microphone to open some minutes after they asked for a download
            self._go("off")
        else:
            self._open()

    def _open(self) -> None:
        self._state = "opening"
        with_microphone_access(self, self._start)

    @Slot(bool)
    def _start(self, allowed: bool) -> None:
        if self._typing is None or self._state != "opening":
            return
        if not allowed:
            self._go("off", "Yeddin may not hear you: System Settings, Privacy & Security, Microphone")
            return
        try:
            self._typing.start(self._language)
        except MicrophoneError as exc:
            log.warning("The microphone doesn't open: %s", exc)
            self._go("off", "No microphone")

    @Slot(float)
    def _on_moved(self, share: float) -> None:
        if self._state == "loading" and (share - self._progress >= 0.005 or share >= 1):
            self._progress = share
            self.changed.emit()

    @Slot(str, str)
    def _on_told(self, state: str, problem: str) -> None:
        if state == Voice.OFF.value:
            self._forget.start()
            self._on_heard(0.0)
        else:
            self._forget.stop()
        self._go(state, problem)

    @Slot(float)
    def _on_heard(self, loudness: float) -> None:
        self._loudness = min(1.0, loudness / _LOUD) if self._state == "listening" else 0.0
        self.loudnessChanged.emit()

    @Slot()
    def _say_nothing(self) -> None:
        self._calm.stop()
        if self._problem:
            self._problem = ""
            self.changed.emit()

    @Slot()
    def _let_go(self) -> None:
        self._forget.stop()
        typing, self._typing = self._typing, None
        if typing is not None:
            typing.close()
