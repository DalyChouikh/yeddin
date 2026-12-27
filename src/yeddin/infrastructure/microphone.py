"""The computer's microphone, through miniaudio, which speaks to the sound system of Windows, macOS and Linux."""

from __future__ import annotations

import array
from collections.abc import Callable, Generator, Sequence

import miniaudio
import numpy as np

from yeddin.domain.ports import RATE, MicrophoneError, Samples

_PIECE_MS = 60


class SystemMicrophone:
    """The one chosen in the system's settings. It is open only between ``start`` and ``stop``."""

    def __init__(self, backends: Sequence[miniaudio.Backend] = ()) -> None:
        self._backends = list(backends)
        self._device: miniaudio.CaptureDevice | None = None

    def start(self, heard: Callable[[Samples], None]) -> None:
        self.stop()
        pieces = _handing_to(heard)
        next(pieces)
        try:
            device = miniaudio.CaptureDevice(
                input_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=1,
                sample_rate=RATE,
                buffersize_msec=_PIECE_MS,
                backends=self._backends or None,
                app_name="Yeddin",
            )
        except miniaudio.MiniaudioError as exc:
            raise MicrophoneError(str(exc)) from exc
        try:
            device.start(pieces)
        except miniaudio.MiniaudioError as exc:
            device.close()
            raise MicrophoneError(str(exc)) from exc
        self._device = device

    def stop(self) -> None:
        device, self._device = self._device, None
        if device is not None:
            device.close()


def _handing_to(heard: Callable[[Samples], None]) -> Generator[None, array.array[float], None]:
    while True:
        samples = yield
        heard(np.frombuffer(samples, np.float32))
