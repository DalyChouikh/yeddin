"""The microphone, on a sound system that only knows silence."""

import threading

import miniaudio
import numpy as np
import pytest

from yeddin.domain.ports import MicrophoneError
from yeddin.infrastructure.microphone import SystemMicrophone


def test_it_hears_until_it_is_stopped():
    pieces, enough = [], threading.Event()

    def heard(samples):
        pieces.append(samples.copy())
        if sum(map(len, pieces)) >= 4_000:
            enough.set()

    microphone = SystemMicrophone([miniaudio.Backend.NULL])
    microphone.start(heard)
    assert enough.wait(20)
    microphone.stop()
    so_far = len(pieces)
    assert pieces[0].dtype == np.float32
    assert not np.concatenate(pieces).any()
    assert not threading.Event().wait(0.3)
    assert len(pieces) == so_far
    microphone.stop()  # twice does no harm


def test_without_a_microphone_it_says_so(monkeypatch):
    def none(**_):
        raise miniaudio.MiniaudioError("failed to init device", -401)

    monkeypatch.setattr(miniaudio, "CaptureDevice", none)
    with pytest.raises(MicrophoneError):
        SystemMicrophone().start(lambda _: None)
