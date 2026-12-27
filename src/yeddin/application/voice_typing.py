"""Voice typing: what is said between ``start`` and ``stop`` is written, phrase by phrase, at each pause.

The microphone hands over its sound; a thread of its own finds the phrases, turns them into text and gives them to
``wrote``. While it works on one, or still loads the model, the next is already being heard. No sound is kept once it
is text.

Nor is the time wasted until the pause is long enough. A model that can follows the phrase while it is being said. With
one that can't, a phrase that seems to be over is read at once, and written if nothing more was said: only where reading
is quick, or going on speaking would have to wait for it.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from enum import StrEnum

import numpy as np

from yeddin.application.dictation import clean
from yeddin.application.phrases import Phrases
from yeddin.domain.ports import RATE, Microphone, Samples, SpeechDetector, Transcriber

log = logging.getLogger(__name__)

#: Nobody spoke for so long: the microphone is closed, as whoever opened it has probably forgotten it.
_FORGOTTEN_S = 20.0
#: Quick enough to be done in vain.
_QUICK_S = 1.0


class Voice(StrEnum):
    OFF = "off"
    LISTENING = "listening"
    WRITING = "writing"  # the microphone is closed, the last phrase is still to come


class VoiceTyping:
    """``changed``, ``wrote`` and ``loudness`` are called from other threads. ``changed`` also says what went wrong.
    ``load`` gets the model when somebody first speaks, and again after ``close``."""

    def __init__(
        self,
        microphone: Microphone,
        detector: SpeechDetector,
        load: Callable[[], Transcriber],
        *,
        changed: Callable[[Voice, str], None],
        wrote: Callable[[str], None],
        loudness: Callable[[float], None],
    ) -> None:
        self._microphone, self._detector, self._load = microphone, detector, load
        self._transcriber: Transcriber | None = None
        self._took = 2 * _QUICK_S  # the last reading, in seconds; the first may be slow
        self._guess: tuple[Samples, str] | None = None
        self._changed, self._wrote, self._loudness = changed, wrote, loudness
        self._heard: queue.SimpleQueue[Samples | None] = queue.SimpleQueue()
        self._unwanted = threading.Event()
        self._thread: threading.Thread | None = None
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    def start(self, language: str) -> None:
        """Raises MicrophoneError."""
        if self.busy:
            return
        self._heard, self._unwanted = queue.SimpleQueue(), threading.Event()
        self._microphone.start(self._hear)
        self._busy = True
        self._thread = threading.Thread(target=self._run, args=(language,), name="voice typing", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """What was said until now is still written."""
        self._microphone.stop()
        self._heard.put(None)

    def drop(self) -> None:
        """Nothing more is written: the text field has gone."""
        self._unwanted.set()
        self.stop()

    def end(self, within_s: float = 5.0) -> bool:
        """Whether its thread has ended: a model finishes what it has begun."""
        self.drop()
        if self._thread is not None:
            self._thread.join(within_s)
        return not self.busy

    def close(self) -> None:
        """Gives the model's memory back. Only when it isn't busy."""
        if self._transcriber is not None:
            self._transcriber.close()
            self._transcriber = None

    def _hear(self, samples: Samples) -> None:
        self._heard.put(samples.copy())
        self._loudness(float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0)

    def _run(self, language: str) -> None:
        self._changed(Voice.LISTENING, "")
        problem = ""
        try:
            if self._transcriber is None:
                problem = "Voice typing doesn't start"
                self._transcriber = self._load()
            problem = "" if self._listen(self._transcriber, language) else "The microphone is silent"
        except Exception:
            log.exception("Voice typing ended")
            problem = problem or "Something went wrong"
        self._guess = None
        self._microphone.stop()
        self._busy = False  # before it says so: whoever hears it may start again at once
        self._changed(Voice.OFF, problem)

    def _listen(self, transcriber: Transcriber, language: str) -> bool:
        """Whether the microphone works: one that is muted or not allowed gives nothing but zeros."""
        phrases = Phrases(self._detector)
        quiet, wrote = 0, False
        sounds, zeros = False, 0  # zeros: how many before the first sound
        while (samples := self._heard.get()) is not None:
            sounds = sounds or bool(samples.any())
            zeros += 0 if sounds else len(samples)
            for phrase in phrases.hear(samples):
                wrote |= self._write(transcriber, phrase, language, wrote)
            if self._heard.empty():
                self._get_ahead(transcriber, phrases, language)
            quiet = 0 if phrases.speaking else quiet + len(samples)
            if quiet > _FORGOTTEN_S * RATE:
                break
        silent = not sounds and zeros > RATE
        if (last := phrases.end()) is not None and not self._unwanted.is_set():
            self._changed(Voice.WRITING, "")
            self._write(transcriber, last, language, wrote)
        return not silent or self._unwanted.is_set()

    def _get_ahead(self, transcriber: Transcriber, phrases: Phrases, language: str) -> None:
        if transcriber.follows:
            if (so_far := phrases.so_far()) is not None:
                transcriber.follow(so_far, language)
        elif self._took < _QUICK_S and (perhaps := phrases.perhaps()) is not None:
            self._guess = perhaps, self._read(transcriber, perhaps, language)

    def _write(self, transcriber: Transcriber, phrase: Samples, language: str, follows: bool) -> bool:
        if self._unwanted.is_set():
            return False
        guess, self._guess = self._guess, None
        known = guess is not None and np.array_equal(guess[0], phrase)
        text = clean(guess[1] if guess and known else self._read(transcriber, phrase, language), language)
        if not text or self._unwanted.is_set():
            return False
        self._wrote(f" {text}" if follows else text)
        return True

    def _read(self, transcriber: Transcriber, phrase: Samples, language: str) -> str:
        begins = time.perf_counter()
        text = transcriber.read(phrase, language)
        self._took = time.perf_counter() - begins
        return text
