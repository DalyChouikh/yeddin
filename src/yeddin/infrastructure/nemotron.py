"""Speech to text on this computer, with Nemotron 3.5 ASR (NVIDIA, OpenMDW 1.1) as sherpa-onnx computes it.

Yeddin uses it for Arabic. It works through speech in steps of 0.56 s while it is still being said, so that after the
last word only a step or two are left (docs/DIFFICULTIES.md, 2026-12-27).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from yeddin.domain.ports import RATE, Samples
from yeddin.infrastructure.processor import threads
from yeddin.infrastructure.speech_engine import give_back_memory, keep_to_letters, library

#: Arabic's, with the signs for its vowels, and those of names like "Windows".
_LETTERS = frozenset(
    [*map(chr, range(0x0621, 0x063B)), *map(chr, range(0x0640, 0x0653)), "\u0670", *"abcdefghijklmnopqrstuvwxyz"]
)
#: Quiet around the speech. Without the first, a quarter more words are wrong; the last lets the last word out.
_BEFORE, _AFTER = np.zeros(int(0.5 * RATE), np.float32), np.zeros(int(0.6 * RATE), np.float32)
_NOTHING: Samples = np.zeros(0, np.float32)


class NemotronTranscriber:
    """Implements the ``Transcriber`` port. Loading takes a few seconds, and 970 MB of memory.

    Its files must be intact: sherpa-onnx ends the whole program over one that it can't read.
    """

    follows = True

    def __init__(self, folder: Path) -> None:
        from sherpa_onnx import OnlineRecognizer

        library()
        self._recognizer: Any = OnlineRecognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(keep_to_letters(folder, _LETTERS, "ar")),
            tokens=str(folder / "tokens.txt"),
            num_threads=threads(),
            decoding_method="greedy_search",
        )
        self._stream: Any = None
        self._heard = _NOTHING  # of the phrase that is being said

    def follow(self, speech: Samples, language: str) -> None:
        if self._recognizer is None:
            return
        known = len(self._heard)
        if self._stream is None or not np.array_equal(speech[:known], self._heard):
            self._stream, known = self._recognizer.create_stream(), 0
            self._stream.set_option("language", language)
            self._stream.accept_waveform(RATE, _BEFORE)
        self._stream.accept_waveform(RATE, speech[known:])
        self._heard = speech
        self._work()

    def read(self, speech: Samples, language: str) -> str:
        if self._recognizer is None:
            return ""
        self.follow(speech, language)
        self._stream.accept_waveform(RATE, _AFTER)
        self._stream.input_finished()
        self._work()
        text = str(self._recognizer.get_result(self._stream)).strip()
        self._stream, self._heard = None, _NOTHING
        return text

    def close(self) -> None:
        self._recognizer = self._stream = None
        give_back_memory()

    def _work(self) -> None:
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)
