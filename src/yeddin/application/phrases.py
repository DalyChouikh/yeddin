"""Cuts what the microphone hears into phrases: from the first word to the next pause.

A phrase is turned into text as a whole, since words get their meaning, capitals and commas from the others around
them. So a pause must be long enough to be one between two sentences, not a moment of thinking about a word.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from yeddin.domain.ports import RATE, Samples, SpeechDetector

_SPEAKS, _SILENT = 0.5, 0.35  # how surely, to begin and to end: in between, nothing changes
_BEGINS_S = 0.1  # shorter is a click or a knock
_BEFORE_S, _AFTER_S = 0.35, 0.25  # kept around a phrase: quiet first and last sounds aren't noticed
PAUSE_S = 0.7
#: Who has spoken for so long without a pause gets the text at the next breath.
_LONG_S, _BREATH_S = 12.0, 0.4
_PERHAPS_S = 0.35  # silence after which a phrase may be over
LONGEST_S = 28.0  # a phrase isn't followed for ever


class Phrases:
    def __init__(self, detector: SpeechDetector, pause_s: float = PAUSE_S) -> None:
        self._detector = detector
        self._piece_s = detector.piece / RATE
        self._pause, self._breath = self._count(pause_s), self._count(min(pause_s, _BREATH_S))
        self._rest = np.zeros(0, np.float32)
        self._before: deque[Samples] = deque(maxlen=self._count(_BEFORE_S + _BEGINS_S))
        self._phrase: list[Samples] = []
        self._loud = self._quiet = 0  # pieces in a row
        self._offered = False  # what was said until this pause
        detector.reset()

    @property
    def speaking(self) -> bool:
        return bool(self._phrase)

    def hear(self, samples: Samples) -> list[Samples]:
        """The phrases that ended with these samples."""
        ended = []
        self._rest = np.concatenate((self._rest, samples))
        size = self._detector.piece
        while len(self._rest) >= size:
            piece, self._rest = self._rest[:size], self._rest[size:]
            if self._ends_with(piece):
                ended.append(self._take())
        return ended

    def so_far(self) -> Samples | None:
        """What has been said of a phrase. What ``hear`` gives in the end begins with it."""
        return self._trimmed() if self._phrase else None

    def perhaps(self) -> Samples | None:
        """The phrase, once in a pause, if it seems to be over: ``hear`` gives the same samples when it surely is,
        unless more is said."""
        if not self._phrase or self._offered or self._quiet < self._count(_PERHAPS_S):
            return None
        self._offered = True
        return self._trimmed()

    def end(self) -> Samples | None:
        """The phrase that was being said, if any: nobody waits for a pause any more."""
        if not self._phrase:
            return None
        self._phrase.append(self._rest)
        self._quiet = 0
        return self._take()

    def _ends_with(self, piece: Samples) -> bool:
        sure = self._detector.read(piece)
        if not self._phrase:
            self._before.append(piece)
            self._loud = self._loud + 1 if sure >= _SPEAKS else 0
            if self._loud >= self._count(_BEGINS_S):
                self._phrase, self._quiet = list(self._before), 0
            return False
        self._phrase.append(piece)
        if sure < _SILENT:
            self._quiet += 1
        elif sure >= _SPEAKS:
            self._quiet, self._offered = 0, False
        enough = self._breath if len(self._phrase) >= self._count(_LONG_S) else self._pause
        return self._quiet >= enough or len(self._phrase) >= self._count(LONGEST_S)

    def _trimmed(self) -> Samples:
        return np.concatenate(self._phrase[: len(self._phrase) - self._spare])

    @property
    def _spare(self) -> int:
        return max(0, self._quiet - self._count(_AFTER_S))

    def _take(self) -> Samples:
        phrase = self._trimmed()
        # What is left over is quiet, and may be the first sound of the next one.
        self._before.clear()
        self._before.extend(self._phrase[len(self._phrase) - self._spare :])
        self._phrase, self._loud, self._quiet, self._offered = [], 0, 0, False
        return phrase

    def _count(self, seconds: float) -> int:
        return max(1, round(seconds / self._piece_s))
