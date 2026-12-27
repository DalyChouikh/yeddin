"""Speech to text on this computer, with Parakeet (NVIDIA, CC BY 4.0) as sherpa-onnx computes it.

It finds out by itself whether it hears English or French, and gets a phrase as a whole. That is quick: a tenth of
Whisper's time for a short sentence (docs/DIFFICULTIES.md, 2026-12-27).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from yeddin.domain.ports import RATE, Samples
from yeddin.infrastructure.processor import threads
from yeddin.infrastructure.speech_engine import give_back_memory, keep_to_letters, library

_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzàâæçéèêëîïôœùûüÿ")
#: How much "nothing was said" loses of its score. Without it, short phrases could stay empty; with 3, a "yes" became
#: "yeah yeah".
_NOTHING_LOSES = 0.5


class ParakeetTranscriber:
    """Implements the ``Transcriber`` port. Loading takes a second or two, and 850 MB of memory.

    Its files must be intact: sherpa-onnx ends the whole program over one that it can't read.
    """

    follows = False

    def __init__(self, folder: Path) -> None:
        from sherpa_onnx import OfflineRecognizer

        library()
        self._recognizer: Any = OfflineRecognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(keep_to_letters(folder, _LETTERS, "en-fr")),
            tokens=str(folder / "tokens.txt"),
            num_threads=threads(),
            model_type="nemo_transducer",
            blank_penalty=_NOTHING_LOSES,
        )

    def follow(self, speech: Samples, language: str) -> None:
        """It has no use for half a phrase."""

    def read(self, speech: Samples, language: str) -> str:
        if self._recognizer is None:
            return ""
        stream = self._recognizer.create_stream()
        stream.accept_waveform(RATE, speech)
        self._recognizer.decode_stream(stream)
        return str(stream.result.text).strip()

    def close(self) -> None:
        self._recognizer = None
        give_back_memory()
