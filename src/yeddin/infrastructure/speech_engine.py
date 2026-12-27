"""What both speech models need from sherpa-onnx, which computes them."""

from __future__ import annotations

import contextlib
import ctypes
import sys
from pathlib import Path

import numpy as np

#: The last step of a joiner adds a number to each syllable's score. In both models' files, which ``model_store`` makes
#: sure of, they begin here.
_SCORES_AT = 8859
_NEVER = -1000.0


def library() -> Path | None:
    """The ONNX Runtime that sherpa-onnx got. Windows has an own, older one: when that is in the program already, it is
    taken for every library of this name, and the first use would end the program."""
    import sherpa_onnx

    if sys.platform != "win32":
        return None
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


def keep_to_letters(folder: Path, letters: frozenset[str], name: str) -> Path:
    """The model's joiner for only some of its languages: a short "stop" could come out as "стоп". Sentences are written
    as before."""
    lines = (folder / "tokens.txt").read_text(encoding="utf-8").splitlines()
    syllables = {int(number): syllable for syllable, number in (line.rsplit(" ", 1) for line in lines)}
    joiner = bytearray((folder / "joiner.int8.onnx").read_bytes())
    scores = np.frombuffer(joiner, "<f4", len(syllables), _SCORES_AT)
    for number, syllable in syllables.items():
        if any(letter.isalpha() and letter.lower() not in letters for letter in syllable):
            scores[number] = _NEVER
    changed = folder / f"joiner.{name}.onnx"
    changed.write_bytes(joiner)
    return changed


def give_back_memory() -> None:
    """What a model has freed goes back to the system. Otherwise the program keeps it for later, on Linux up to 800 MB:
    see docs/DIFFICULTIES.md, 2026-12-27."""
    with contextlib.suppress(OSError, AttributeError):  # a C library without it
        if sys.platform == "linux":
            ctypes.CDLL("libc.so.6").malloc_trim(ctypes.c_size_t(0))
        elif sys.platform == "darwin":
            ctypes.CDLL("/usr/lib/libSystem.B.dylib").malloc_zone_pressure_relief(None, ctypes.c_size_t(0))
        else:
            ctypes.CDLL("ucrtbase")._heapmin()
