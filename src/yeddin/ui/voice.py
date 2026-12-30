"""The keyboard's microphone key: opens the microphone, and says how things stand.

    off -> asking -> off                    the first time in a language: may its model be downloaded?
    off -> opening -> listening -> writing -> off

Nothing is downloaded unless the user agreed to it (``Pack``), and the microphone is only open while the key is lit. It
opens at once: the model is loaded while the user already speaks. What is said is in the keyboard's language, also when
that changes meanwhile.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from yeddin.application.voice_typing import Voice, VoiceTyping
from yeddin.bootstrap import build_voice
from yeddin.domain.ports import MicrophoneError
from yeddin.ui.access import with_microphone_access
from yeddin.ui.packs import Pack, Packs

log = logging.getLogger(__name__)

#: A speech model takes up to 100 MB of memory, so it goes soon after its last use. Loading it again takes half a
#: second, which passes while the user already speaks.
_KEEP_MS = 60_000
_PROBLEM_MS = 6_000
_LOUD = 0.12  # the loudness of a voice near the microphone


class VoiceKey(QObject):
    changed = Signal()
    loudnessChanged = Signal()
    wrote = Signal(str)
    _told = Signal(str, str)
    _heard = Signal(float)

    def __init__(
        self,
        packs: Packs,
        language: str,
        build: Callable[..., VoiceTyping] = build_voice,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._packs, self._build = packs, build
        self._state, self._problem, self._loudness = "off", "", 0.0
        self._typing: VoiceTyping | None = None
        self._language = language  # the keyboard's
        self._spoken = ""  # what ``_typing`` writes; "" while the language's model isn't there
        self._asks_next = False  # once the microphone is closed
        self._complaint = ""  # to be told then
        self._forget = QTimer(self, interval=_KEEP_MS, singleShot=True)
        self._forget.timeout.connect(self._let_go)
        self._calm = QTimer(self, interval=_PROBLEM_MS, singleShot=True)
        self._calm.timeout.connect(self._say_nothing)
        self._told.connect(self._on_told)
        self._heard.connect(self._on_heard)
        packs.changed.connect(self._on_packs)
        for one in packs.packs:
            one.leaving.connect(self._on_leaving)

    state = Property(str, lambda self: self._state, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    loudness = Property(float, lambda self: self._loudness, notify=loudnessChanged)
    #: Of the keyboard's language; null if it can't be spoken.
    pack = Property(QObject, lambda self: self._pack, notify=changed)
    #: The microphone is open, and the language is one whose model isn't there.
    deaf = Property(bool, lambda self: self._state == "listening" and not self._spoken, notify=changed)

    @property
    def busy(self) -> bool:
        """What is being said, or was just said, is still to be written."""
        return self._state in ("opening", "listening", "writing")

    @property
    def _pack(self) -> Pack | None:
        return self._packs.of(self._language)

    @property
    def _there(self) -> bool:
        return self._pack is not None and self._pack.look()

    def press(self) -> None:
        self._say_nothing()
        match self._state:
            case "off":
                self._open_or_ask()
            case "asking":
                self._go("off")
            case "listening" if self._typing is not None:
                self._asks_next = not self._spoken
                self._typing.stop()

    def change(self, language: str) -> None:
        """The keyboard has another language."""
        self._language = language
        if self._state == "asking":
            self._state = "off"
        self._speak()
        self.changed.emit()

    def _speak(self) -> None:
        """Once the microphone is open: in the keyboard's language, if that is possible."""
        spoken = self._language if self._there else ""
        if self._state == "listening" and self._typing is not None and spoken != self._spoken:
            self._spoken = spoken
            self._typing.change(spoken)

    def _open_or_ask(self) -> None:
        if self._there:
            self._open()
        elif self._pack is not None and self._pack.missing:
            self._go("asking")

    @Slot()
    def download(self) -> None:
        if self._state == "asking" and self._pack is not None:
            self._pack.download()
            self._go("off")  # nobody expects the microphone to open minutes after they asked for a download

    @Slot()
    def drop(self) -> None:
        """The keyboard has gone. Nothing more is written; a download goes on, since it was asked for."""
        self._asks_next = False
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
        """Not now."""
        self._go("off")

    def end(self) -> None:
        if self._typing is not None and not self._typing.end():
            log.warning("The speech model is still at work")
            return
        self._let_go()

    def _go(self, state: str, problem: str = "") -> None:
        self._state, self._problem = state, problem
        if problem:
            self._calm.start()
        self.changed.emit()

    @Slot()
    def _on_packs(self) -> None:
        self._speak()  # its model has come
        if self._state == "asking" and self._pack is not None and not self._pack.missing:
            self._state = "off"  # answered in the settings
        self.changed.emit()

    @Slot()
    def _on_leaving(self) -> None:
        self.end()

    def _open(self) -> None:
        self._go("opening")
        with_microphone_access(self, self._start)

    @Slot(bool)
    def _start(self, allowed: bool) -> None:
        if self._state != "opening":
            return
        if not allowed:
            self._go("off", "Yeddin may not hear you: System Settings, Privacy & Security, Microphone")
            return
        if not self._there:  # the language has changed while the system asked
            self._go("off")
            return
        self._forget.stop()
        if self._typing is None:
            self._typing = self._build(
                self._packs.speech,
                changed=lambda voice, problem: self._told.emit(voice.value, problem),
                wrote=self.wrote.emit,
                loudness=self._heard.emit,
            )
        self._spoken = self._language
        try:
            self._typing.start(self._spoken)
        except MicrophoneError as exc:
            log.warning("The microphone doesn't open: %s", exc)
            self._go("off", "No microphone")

    @Slot(str, str)
    def _on_told(self, state: str, problem: str) -> None:
        if state == Voice.OFF.value:
            problem, self._complaint = problem or self._complaint, ""
            self._forget.start()
            self._on_heard(0.0)
        else:
            self._forget.stop()
        self._go(state, problem)
        if state == Voice.OFF.value and self._asks_next:
            self._asks_next = False
            self._open_or_ask()
        self._speak()  # the language has changed before the microphone was open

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
        if self._typing is not None:
            self._typing.close()
