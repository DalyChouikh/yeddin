"""Speech to text on this computer, with Parakeet (NVIDIA, CC BY 4.0) as sherpa-onnx computes it.

It finds out by itself whether it hears English or French. Its work grows with what is said, where
Whisper always works on half a minute: a short sentence takes a tenth of the time (docs/DIFFICULTIES.md, 2026-12-27).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

import numpy as np

from yeddin.domain.ports import RATE, Samples
from yeddin.infrastructure.processor import threads

log = logging.getLogger(__name__)

#: Everything else is for one of the 23 other languages: a short "stop" could come out as "стоп".
_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzàâæçéèêëîïôœùûüÿ")
#: The last step of the joiner adds a number to each syllable's score. They begin here in the file, whose content
#: ``model_store`` makes sure of.
_SCORES_AT = 8859
_NEVER = -1000.0
#: How much "nothing was said" loses of its score. Without it, short phrases could stay empty; with 3, a "yes" became
#: "yeah yeah".
_NOTHING_LOSES = 0.5


def library() -> Path | None:
    """The ONNX Runtime that sherpa-onnx got. Windows has an own, older one: when that is in the program already, it is
    taken for every library of this name, and the first use would end the program."""
    import sherpa_onnx

    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.GetModuleHandleW.argtypes, kernel.GetModuleHandleW.restype = [wintypes.LPCWSTR], wintypes.HMODULE
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    name = ctypes.create_unicode_buffer(32_768)
    kernel.GetModuleFileNameW(kernel.GetModuleHandleW("onnxruntime.dll"), name, len(name))
    used = Path(name.value)
    if Path(str(sherpa_onnx.__file__)).parent not in used.parents:
        raise RuntimeError(f"another ONNX Runtime is in the way: {used}")
    return used


def _keep_to_letters(folder: Path) -> Path:
    """The joiner for English and French. Sentences are written as before; only the letters of others are gone."""
    lines = (folder / "tokens.txt").read_text(encoding="utf-8").splitlines()
    syllables = {int(number): syllable for syllable, number in (line.rsplit(" ", 1) for line in lines)}
    joiner = bytearray((folder / "joiner.int8.onnx").read_bytes())
    scores = np.frombuffer(joiner, "<f4", len(syllables), _SCORES_AT)
    for number, syllable in syllables.items():
        if any(letter.isalpha() and letter.lower() not in _LETTERS for letter in syllable):
            scores[number] = _NEVER
    changed = folder / "joiner.en-fr.onnx"
    changed.write_bytes(joiner)
    return changed


class ParakeetTranscriber:
    """Implements the ``Transcriber`` port. Loading takes a second or two, and 850 MB of memory.

    Its files must be intact: sherpa-onnx ends the whole program over one that it can't read.
    """

    def __init__(self, folder: Path) -> None:
        from sherpa_onnx import OfflineRecognizer

        library()
        self._recognizer: Any = OfflineRecognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(_keep_to_letters(folder)),
            tokens=str(folder / "tokens.txt"),
            num_threads=threads(),
            model_type="nemo_transducer",
            blank_penalty=_NOTHING_LOSES,
        )

    def read(self, speech: Samples, language: str) -> str:
        if self._recognizer is None:
            return ""
        stream = self._recognizer.create_stream()
        stream.accept_waveform(RATE, speech)
        self._recognizer.decode_stream(stream)
        return str(stream.result.text).strip()

    def close(self) -> None:
        self._recognizer = None
