"""Voice typing: what is said between ``start`` and ``stop`` is written, phrase by phrase, at each pause.

The microphone hands over its sound; a thread of its own finds the phrases, turns them into text and gives them to
``wrote``. While it works on one, or still loads the model, the next is already being heard. No sound is kept once it
is text.

Nor is the time wasted until the pause is long enough: a phrase that seems to be over is read at once, and written if
nothing more was said. Only where reading is quick, or going on speaking would have to wait for it.

The language may change while the microphone is open. Each has its own model; only one is in memory at a time.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Mapping
from enum import StrEnum

import numpy as np

from yeddin.application.dictation import clean, continued
from yeddin.application.phrases import Phrases
from yeddin.domain.ports import RATE, Microphone, Samples, SpeechDetector, Transcriber

log = logging.getLogger(__name__)

#: Nobody spoke for so long: the microphone is closed, as whoever opened it has probably forgotten it.
_FORGOTTEN_S = 20.0
#: Quick enough to be done in vain.
_QUICK_S = 1.0
_GOES_ON = "..."  # what a model writes at the end of a phrase after which the sentence isn't over


Load = Callable[[], Transcriber]


class _NotLoadedError(Exception):
    """The speech model isn't usable."""


class Voice(StrEnum):
    OFF = "off"
    LISTENING = "listening"
    WRITING = "writing"  # the microphone is closed, the last phrase is still to come


class VoiceTyping:
    """``changed``, ``wrote`` and ``loudness`` are called from other threads. ``changed`` also says what went wrong.
    ``models`` has what loads each language's model: called when somebody first speaks, and again after ``close``."""

    def __init__(
        self,
        microphone: Microphone,
        detector: SpeechDetector,
        models: Mapping[str, Load],
        *,
        changed: Callable[[Voice, str], None],
        wrote: Callable[[str], None],
        loudness: Callable[[float], None],
    ) -> None:
        self._microphone, self._detector, self._models = microphone, detector, models
        self._transcriber: Transcriber | None = None
        self._loaded = ""  # the language of ``_transcriber``
        self._took = 2 * _QUICK_S  # the last reading, in seconds; the first may be slow
        self._guess: tuple[Samples, str] | None = None
        self._goes_on = False  # the sentence, after what was written last
        self._changed, self._wrote, self._loudness = changed, wrote, loudness
        self._heard: queue.SimpleQueue[Samples | str | None] = queue.SimpleQueue()  # a str: the language from here on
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

    def change(self, language: str) -> None:
        """What is said from now on is in another language, or, if it is "", isn't written at all."""
        self._heard.put(language)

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
        problem, self._goes_on = "", False
        try:
            self._model_for(language)
            problem = "" if self._listen(language) else "The microphone is silent"
        except _NotLoadedError:
            log.exception("The speech model isn't loaded")
            problem = "Voice typing doesn't start"
        except Exception:
            log.exception("Voice typing ended")
            problem = "Something went wrong"
        self._guess = None
        self._microphone.stop()
        self._busy = False  # before it says so: whoever hears it may start again at once
        self._changed(Voice.OFF, problem)

    def _model_for(self, language: str) -> Transcriber | None:
        """None if what is said isn't to be written."""
        if not language:
            return None
        if self._transcriber is None or self._loaded != language:
            self.close()
            self._took = 2 * _QUICK_S
            try:
                self._transcriber = self._models[language]()
            except Exception as exc:
                raise _NotLoadedError from exc
            self._loaded = language
        return self._transcriber

    def _listen(self, language: str) -> bool:
        """Whether the microphone works: one that is muted or not allowed gives nothing but zeros."""
        phrases = Phrases(self._detector)
        quiet, wrote = 0, False
        sounds, zeros = False, 0  # zeros: how many before the first sound
        while (samples := self._heard.get()) is not None:
            if isinstance(samples, str):
                if (last := phrases.end()) is not None:
                    wrote |= self._write(last, language, wrote)
                language, phrases, quiet, self._goes_on = samples, Phrases(self._detector), 0, False
                continue
            sounds = sounds or bool(samples.any())
            zeros += 0 if sounds else len(samples)
            for phrase in phrases.hear(samples):
                wrote |= self._write(phrase, language, wrote)
            if self._heard.empty() and phrases.speaking:
                self._get_ahead(phrases, language)
            quiet = 0 if phrases.speaking and language else quiet + len(samples)
            if quiet > _FORGOTTEN_S * RATE:
                break
        silent = not sounds and zeros > RATE
        if (last := phrases.end()) is not None and not self._unwanted.is_set():
            self._changed(Voice.WRITING, "")
            self._write(last, language, wrote)
        return not silent or self._unwanted.is_set()

    def _get_ahead(self, phrases: Phrases, language: str) -> None:
        """Somebody is speaking. After a change of the language it is only now that its model is loaded: the key goes
        through all languages, and most are only passed."""
        if (transcriber := self._model_for(language)) is None:
            return
        if self._took < _QUICK_S and (perhaps := phrases.perhaps()) is not None:
            self._guess = perhaps, self._read(transcriber, perhaps)

    def _write(self, phrase: Samples, language: str, follows: bool) -> bool:
        if self._unwanted.is_set() or (transcriber := self._model_for(language)) is None:
            return False
        guess, self._guess = self._guess, None
        known = guess is not None and np.array_equal(guess[0], phrase)
        text = clean(guess[1] if guess and known else self._read(transcriber, phrase), language)
        if not text or self._unwanted.is_set():
            return False
        if self._goes_on:
            text = continued(text, language)
        self._goes_on = text.endswith(_GOES_ON)
        text = text.removesuffix(_GOES_ON)
        self._wrote(f" {text}" if follows else text)
        return True

    def _read(self, transcriber: Transcriber, phrase: Samples) -> str:
        begins = time.perf_counter()
        text = transcriber.read(phrase)
        self._took = time.perf_counter() - begins
        return text
