"""The keyboard's microphone key: gets the speech model once, opens the microphone, and says how things stand.

    off -> asking -> loading -> off        the first time in a language: may its model be downloaded?
    off -> opening -> listening -> writing -> off

Nothing is downloaded unless the user agreed to it, and the microphone is only open while the key is lit. It opens at
once: the model is loaded while the user already speaks.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from yeddin.application.voice_typing import Voice, VoiceTyping
from yeddin.bootstrap import SpeechModel, build_speech
from yeddin.domain.ports import MicrophoneError
from yeddin.infrastructure.model_store import DiskFullError
from yeddin.ui.access import with_microphone_access

log = logging.getLogger(__name__)

#: A speech model needs about as much memory as its file is large, so it goes when it hasn't been used for a while.
_KEEP_MS = 5 * 60_000
_PROBLEM_MS = 6_000
_LOUD = 0.12  # the loudness of a voice near the microphone


class _GaveUpError(Exception):
    """The download was stopped by the user."""


class VoiceKey(QObject):
    changed = Signal()
    loudnessChanged = Signal()
    wrote = Signal(str)
    _fetched = Signal(str)
    _moved = Signal(float)
    _told = Signal(str, str)
    _heard = Signal(float)

    def __init__(
        self, speech: Callable[[], Mapping[str, SpeechModel]] = build_speech, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._speech = speech()
        self._state, self._problem, self._progress, self._loudness = "off", "", 0.0, 0.0
        self._typing: VoiceTyping | None = None
        self._model: SpeechModel | None = None  # the one that ``_typing`` works with
        self._language = ""
        self._complaint = ""  # to be told once the microphone is closed
        self._wanted = threading.Event()  # the user still waits for what is being prepared
        self._forget = QTimer(self, interval=_KEEP_MS, singleShot=True)
        self._forget.timeout.connect(self._let_go)
        self._calm = QTimer(self, interval=_PROBLEM_MS, singleShot=True)
        self._calm.timeout.connect(self._say_nothing)
        self._fetched.connect(self._on_fetched)
        self._moved.connect(self._on_moved)
        self._told.connect(self._on_told)
        self._heard.connect(self._on_heard)

    state = Property(str, lambda self: self._state, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    progress = Property(float, lambda self: self._progress, notify=changed)
    loudness = Property(float, lambda self: self._loudness, notify=loudnessChanged)
    megabytes = Property(int, lambda self: self._wanted_model.megabytes if self._language else 0, notify=changed)

    @property
    def languages(self) -> frozenset[str]:
        """Those that this computer can write down."""
        return frozenset(self._speech)

    @property
    def _wanted_model(self) -> SpeechModel:
        return self._speech[self._language]

    def press(self, language: str) -> None:
        self._say_nothing()
        match self._state:
            case "off":
                self._language = language
                if self._wanted_model.is_there():
                    self._open()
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
            self._wanted = wanted = threading.Event()
            wanted.set()
            self._go("loading")
            fetch = threading.Thread(
                target=self._fetch, args=(wanted, self._wanted_model), name="download", daemon=True
            )
            fetch.start()

    @Slot()
    def drop(self) -> None:
        """The keyboard has gone. Nothing more is written; a download goes on, since it was asked for."""
        if self._typing is not None and self._state in ("listening", "writing"):
            self._typing.drop()
        elif self._state in ("asking", "opening"):
            self._go("off")

    def complain(self, problem: str) -> None:
        """What was said can't be typed."""
        if self._typing is not None and self._state in ("listening", "writing"):
            self._complaint = problem
            self._typing.drop()
        else:
            self._go(self._state, problem)

    @Slot()
    def give_up(self) -> None:
        """Not now, or: stop the download."""
        self._wanted.clear()
        self._go("off")

    def end(self) -> None:
        self._wanted.clear()
        if self._typing is not None and not self._typing.end():
            log.warning("The speech model is still at work")
            return
        self._let_go()

    def _go(self, state: str, problem: str = "") -> None:
        self._state, self._problem = state, problem
        if problem:
            self._calm.start()
        self.changed.emit()

    def _fetch(self, wanted: threading.Event, model: SpeechModel) -> None:
        def moved(done: int, total: int) -> None:
            if not wanted.is_set():
                raise _GaveUpError
            self._moved.emit(done / total if total else 0.0)

        problem = ""
        try:
            model.download(moved)
        except _GaveUpError:
            return
        except Exception as exc:
            log.warning("The speech model wasn't downloaded: %s", exc)
            problem = "The disk is full" if isinstance(exc, DiskFullError) else "No connection"
        if wanted.is_set():
            self._fetched.emit(problem)

    @Slot(str)
    def _on_fetched(self, problem: str) -> None:
        self._go("off", problem)  # nobody expects the microphone to open some minutes after they asked for a download

    def _open(self) -> None:
        self._state = "opening"
        with_microphone_access(self, self._start)

    @Slot(bool)
    def _start(self, allowed: bool) -> None:
        if self._state != "opening":
            return
        if not allowed:
            self._go("off", "Yeddin may not hear you: System Settings, Privacy & Security, Microphone")
            return
        self._forget.stop()
        try:
            self._typing_with(self._wanted_model).start(self._language)
        except MicrophoneError as exc:
            log.warning("The microphone doesn't open: %s", exc)
            self._go("off", "No microphone")

    def _typing_with(self, model: SpeechModel) -> VoiceTyping:
        if self._typing is None or self._model is not model:
            self._let_go()
            self._model = model
            self._typing = model.typing(
                changed=lambda voice, problem: self._told.emit(voice.value, problem),
                wrote=self.wrote.emit,
                loudness=self._heard.emit,
            )
        return self._typing

    @Slot(float)
    def _on_moved(self, share: float) -> None:
        if self._state == "loading" and (share - self._progress >= 0.005 or share >= 1):
            self._progress = share
            self.changed.emit()

    @Slot(str, str)
    def _on_told(self, state: str, problem: str) -> None:
        if state == Voice.OFF.value:
            problem, self._complaint = problem or self._complaint, ""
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
