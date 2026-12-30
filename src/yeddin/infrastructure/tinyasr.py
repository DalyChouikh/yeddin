"""Speech to text on this computer, with TinyASR (Telegram, Apache 2.0): one pack of about 32 MB for each language.

Its engine is a library without parts of anybody else's, which ``installer/speech_engine.py`` builds from the published
source. It gets a phrase as a whole (docs/DIFFICULTIES.md, 2026-12-30).
"""

from __future__ import annotations

import contextlib
import ctypes
import gzip
import json
import struct
import sys
from pathlib import Path
from typing import Any

import numpy as np

from yeddin.domain.ports import RATE, Samples

_FOLDER = Path(__file__).parent / "native"
_NAMES = {"win32": "tinyasr.dll", "darwin": "libtinyasr.dylib"}
#: More of them hardly help: 0.22 s for a sentence of 10 s with one, 0.17 with two, 0.15 with three.
_THREADS = 2
_LOUDNESS = 0.06  # of every phrase: a very quiet microphone made most of the words wrong
_QUIET = np.zeros(RATE // 2, np.float32)
#: The numbers that the engine expects of a detector of speech, and how many of each.
_DETECTOR = {
    "stft.forward_basis_buffer": 258 * 256,
    "encoder.0.reparam_conv.weight": 128 * 129 * 3,
    "encoder.0.reparam_conv.bias": 128,
    "encoder.1.reparam_conv.weight": 64 * 128 * 3,
    "encoder.1.reparam_conv.bias": 64,
    "encoder.2.reparam_conv.weight": 64 * 64 * 3,
    "encoder.2.reparam_conv.bias": 64,
    "encoder.3.reparam_conv.weight": 128 * 64 * 3,
    "encoder.3.reparam_conv.bias": 128,
    "decoder.rnn.weight_ih": 512 * 128,
    "decoder.rnn.weight_hh": 512 * 128,
    "decoder.rnn.bias_ih": 512,
    "decoder.rnn.bias_hh": 512,
    "decoder.decoder.2.weight": 128,
    "decoder.decoder.2.bias": 1,
}


class TinyAsrTranscriber:
    """Implements the ``Transcriber`` port. Loading takes half a second. It needs less than 100 MB of memory."""

    def __init__(self, pack: Path, language: str) -> None:
        self._engine, self._language = library(), language.encode()
        asr, detector = gzip.decompress(pack.read_bytes()), _always_speech()
        self._problem = ctypes.create_string_buffer(500)
        self._models = self._engine.tinyasr_load(asr, len(asr), detector, len(detector), self._problem, 500)
        if not self._models:
            raise RuntimeError(self._problem.value.decode(errors="replace"))
        self._engine.tinyasr_set_threads(self._models, _THREADS)

    def read(self, speech: Samples) -> str:
        """Without quiet before them, half of the English and French words said on their own stayed empty. Half of
        the English ones that still do are understood when it hears them twice."""
        if self._models is None or not len(speech):
            return ""
        level = float(np.sqrt(np.mean(np.square(speech))))
        sound = speech * (_LOUDNESS / max(level, 1e-6))
        words = self._words(_QUIET, sound)
        if not words:
            words, again = self._words(_QUIET, sound, _QUIET, sound), (len(_QUIET) * 1.5 + len(sound)) / RATE
            words = [word for word in words if word["start"] < again] or words
        return " ".join(word["text"] for word in words)

    def _words(self, *sounds: Samples) -> list[dict[str, Any]]:
        """Each with its ``text``, and when it starts."""
        sound = np.concatenate(sounds, dtype=np.float32)
        beam = 0  # as wide as its makers advise
        said = self._engine.tinyasr_file_new(self._models, self._language, beam, self._problem, 500)
        if not said:
            raise RuntimeError(self._problem.value.decode(errors="replace"))
        try:
            self._engine.tinyasr_file_push(said, sound.ctypes.data, len(sound))
            self._engine.tinyasr_file_finish(said)
            parts = iter(lambda: self._engine.tinyasr_file_next(said), None)
            return [word for part in parts for word in json.loads(part)]
        finally:
            self._engine.tinyasr_file_free(said)

    def close(self) -> None:
        self._engine.tinyasr_free(self._models)
        self._models = None
        if sys.platform == "linux":  # which would keep it for later; the others give it back by themselves
            with contextlib.suppress(OSError, AttributeError):  # another C library
                ctypes.CDLL("libc.so.6").malloc_trim(ctypes.c_size_t(0))


def library() -> Any:
    """The engine, ready to be called."""
    engine = ctypes.CDLL(str(_FOLDER / _NAMES.get(sys.platform, "libtinyasr.so")))
    thing, text, size, number = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint32
    for name, gives, takes in (
        ("load", thing, (text, size, text, size, text, size)),
        ("set_threads", None, (thing, number)),
        ("free", None, (thing,)),
        ("version", number, ()),
        ("file_new", thing, (thing, text, number, text, size)),
        ("file_push", None, (thing, thing, size)),
        ("file_finish", None, (thing,)),
        ("file_next", text, (thing,)),
        ("file_free", None, (thing,)),
    ):
        function = getattr(engine, f"tinyasr_{name}")
        function.restype, function.argtypes = gives, takes
    return engine


def _always_speech() -> bytes:
    """The engine looks for speech by itself too, and doesn't run without a detector. It gets one that always says yes:
    what comes here was found by Yeddin's, and must not be lost to a second opinion. In the form of an ONNX file, with
    zeros for all numbers but the last, which is added to the answer."""
    numbers = {name: bytes(4 * count) for name, count in _DETECTOR.items()}
    numbers["decoder.decoder.2.bias"] = struct.pack("<f", 20.0)
    floats = b"\x10\x01"
    tensors = (
        _part(5, _part(1, _length(len(raw) // 4)) + floats + _part(8, f"16k/{name}".encode()) + _part(9, raw))
        for name, raw in numbers.items()
    )
    return _part(7, b"".join(tensors))


def _part(field: int, content: bytes) -> bytes:
    return bytes([field << 3 | 2]) + _length(len(content)) + content


def _length(number: int) -> bytes:
    """Seven bits in each byte; the eighth says that more follow."""
    return bytes([number & 127 | 128]) + _length(number >> 7) if number > 127 else bytes([number])
