"""Speech to text on this computer, with Whisper (OpenAI, MIT) as whisper.cpp computes it.

Give it speech only: from noise it makes up a sentence (docs/DIFFICULTIES.md, 2026-12-27).
"""

from __future__ import annotations

import importlib
import os
import platform
from pathlib import Path

import numpy as np

from yeddin.domain.ports import RATE, Samples

_SHORTEST_S = 1.1  # whisper.cpp ignores what is shorter than a second
_NEEDS = ("AVX2", "FMA3", "F16C")  # what its packages for Intel and AMD are built for; without them it would crash


class WhisperUnavailableError(RuntimeError):
    """This computer can't run it, or its file is damaged."""


def threads(cores: int | None = None) -> int:
    """Half of them, since a system usually counts every core twice, but three of four: one is enough for the hand
    (docs/DIFFICULTIES.md, 2026-12-27)."""
    cores = cores or os.cpu_count() or 2
    return max(1, min(6, max(cores // 2, min(3, cores - 1))))


def processor_lacks() -> list[str]:
    """NumPy knows what this one can. Other makes, like Apple's, need none of it, and NumPy says that they lack it."""
    if platform.machine().lower() not in ("x86_64", "amd64"):
        return []
    has: dict[str, bool] = importlib.import_module("numpy._core._multiarray_umath").__cpu_features__
    return [name for name in _NEEDS if not has[name]]


class WhisperTranscriber:
    """Implements the ``Transcriber`` port. Loading takes a fraction of a second, but as much memory as the file."""

    def __init__(self, path: Path) -> None:
        if lacking := processor_lacks():
            raise WhisperUnavailableError(f"This processor has no {', '.join(lacking)}")
        if not path.is_file():  # or pywhispercpp takes it for a name, and downloads what it thinks is meant
            raise WhisperUnavailableError(f"{path} is missing")
        from pywhispercpp.model import Model

        try:
            self._model: Model | None = Model(
                str(path),
                redirect_whispercpp_logs_to=None,
                n_threads=threads(),
                print_progress=False,
                print_realtime=False,
                print_timestamps=False,
                no_timestamps=True,
                no_context=True,
                suppress_nst=True,  # no "[Music]", no notes
            )
        except (RuntimeError, ValueError, OSError) as exc:
            raise WhisperUnavailableError(str(exc)) from exc

    def read(self, speech: Samples, language: str) -> str:
        if self._model is None:
            return ""
        missing = int(_SHORTEST_S * RATE) - len(speech)
        if missing > 0:
            speech = np.concatenate((speech, np.zeros(missing, np.float32)))
        parts = self._model.transcribe(np.ascontiguousarray(speech), language=language)
        return " ".join(part.text.strip() for part in parts).strip()

    def close(self) -> None:
        self._model = None
