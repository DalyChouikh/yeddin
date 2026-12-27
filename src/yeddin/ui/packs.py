"""What voice typing needs for some languages: a speech model of hundreds of megabytes.

    missing -> loading -> there -> missing

It is downloaded when the user asks for it, in the settings or on the keyboard, and goes on whatever is closed. If
Yeddin quits meanwhile, what has arrived is kept, and the next download goes on from there.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping

from PySide6.QtCore import Property, QObject, Signal, Slot

from yeddin.bootstrap import SpeechModel, build_speech
from yeddin.infrastructure.model_store import DiskFullError, PausedError

log = logging.getLogger(__name__)

_NAMES = {"en": "English", "fr": "French", "ar": "Arabic"}


class _GaveUpError(Exception):
    """The download was stopped by the user."""


class Pack(QObject):
    """One speech model, with the languages that it knows."""

    changed = Signal()
    finished = Signal(str)  # what went wrong, or ""
    leaving = Signal()  # its files are about to be removed
    _moved = Signal(object, float)
    _fetched = Signal(object, str)

    def __init__(self, model: SpeechModel, languages: tuple[str, ...], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.model, self.languages = model, languages
        self.share, self._problem = 0.0, ""  # share: what has arrived
        self._alone = threading.Lock()  # one that was stopped may still wait for the network, and it is the same file
        self._wanted: threading.Event | None = None  # while it is downloaded; cleared, the download ends
        self._quitting = False
        self._there = model.is_there()
        self._moved.connect(self._on_moved)
        self._fetched.connect(self._on_fetched)

    @property
    def loading(self) -> bool:
        return self._wanted is not None

    @property
    def there(self) -> bool:
        return self._there and not self.loading

    @property
    def missing(self) -> bool:
        return not self._there and not self.loading

    state = Property(
        str, lambda self: "loading" if self.loading else "there" if self.there else "missing", notify=changed
    )
    progress = Property(float, lambda self: self.share, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)  # of the last download
    megabytes = Property(int, lambda self: self.model.megabytes, constant=True)
    name = Property(str, lambda self: ", ".join(_NAMES[language] for language in self.languages), constant=True)

    def look(self) -> bool:
        """Whether its files are there. They may have been removed by hand."""
        there = self.model.is_there()
        if there != self._there and not self.loading:
            self._there = there
            self.changed.emit()
        return self.there

    @Slot()
    def download(self) -> None:
        if not self.missing:
            return
        self.share, self._problem = 0.0, ""
        self._wanted = wanted = threading.Event()
        wanted.set()
        threading.Thread(target=self._fetch, args=(wanted,), name="download", daemon=True).start()
        self.changed.emit()

    @Slot()
    def stop(self) -> None:
        if self._wanted is not None:
            self._wanted.clear()
            self._wanted = None
            self.changed.emit()

    @Slot()
    def remove(self) -> None:
        if not self.there:
            return
        self.leaving.emit()
        try:
            self.model.remove()
        except OSError as exc:
            log.warning("The speech model can't be removed: %s", exc)
        self.look()

    def end(self) -> None:
        self._quitting = True

    def _fetch(self, wanted: threading.Event) -> None:
        def moved(done: int, total: int) -> None:
            if self._quitting:
                raise PausedError
            if not wanted.is_set():
                raise _GaveUpError
            self._moved.emit(wanted, done / total if total else 0.0)

        problem = ""
        try:
            with self._alone:
                moved(0, 1)
                self.model.download(moved)
        except (_GaveUpError, PausedError):
            return
        except Exception as exc:
            log.warning("The speech model wasn't downloaded: %s", exc)
            problem = "The disk is full" if isinstance(exc, DiskFullError) else "No connection"
        if not self._quitting:
            self._fetched.emit(wanted, problem)

    @Slot(object, float)
    def _on_moved(self, wanted: threading.Event, share: float) -> None:
        if wanted is self._wanted and (share - self.share >= 0.005 or share >= 1):
            self.share = share
            self.changed.emit()

    @Slot(object, str)
    def _on_fetched(self, wanted: threading.Event, problem: str) -> None:
        if wanted is not self._wanted:
            return
        self._wanted, self._problem = None, problem
        self._there = self.model.is_there()
        self.changed.emit()
        self.finished.emit(problem)


class Packs(QObject):
    changed = Signal()
    finished = Signal(str, str)  # the pack's name, and what went wrong, or ""

    def __init__(self, speech: Mapping[str, SpeechModel] | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        speech = build_speech() if speech is None else speech
        self.packs: list[Pack] = []
        for model in dict.fromkeys(speech.values()):
            pack = Pack(model, tuple(language for language, its in speech.items() if its is model), self)
            pack.changed.connect(self.changed)
            pack.finished.connect(lambda problem, name=pack.name: self.finished.emit(name, problem))
            self.packs.append(pack)

    @property
    def share(self) -> float | None:
        """What has arrived of all downloads together. None if there are none."""
        sizes = [(pack.model.megabytes, pack.share) for pack in self.packs if pack.loading]
        return sum(size * share for size, share in sizes) / sum(size for size, _ in sizes) if sizes else None

    all = Property(list, lambda self: self.packs, constant=True)
    loading = Property(bool, lambda self: self.share is not None, notify=changed)
    progress = Property(float, lambda self: self.share or 0.0, notify=changed)

    @property
    def speech(self) -> dict[str, SpeechModel]:
        return {language: pack.model for pack in self.packs for language in pack.languages}

    def of(self, language: str) -> Pack | None:
        return next((pack for pack in self.packs if language in pack.languages), None)

    def end(self) -> None:
        for pack in self.packs:
            pack.end()
