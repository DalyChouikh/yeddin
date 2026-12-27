"""What can be checked without Whisper's file, which isn't part of the app."""

import platform

import pytest

from yeddin.infrastructure.processor import threads
from yeddin.infrastructure.whisper import WhisperTranscriber, WhisperUnavailableError, processor_lacks


def test_the_hand_keeps_a_core():
    assert [threads(cores) for cores in (1, 2, 4, 6, 8, 12, 32)] == [1, 1, 3, 3, 4, 6, 6]


def test_apples_processors_lack_nothing(monkeypatch):
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    assert not processor_lacks()


def test_it_never_takes_a_missing_file_for_a_name_to_download(tmp_path):
    with pytest.raises(WhisperUnavailableError, match="missing"):
        WhisperTranscriber(tmp_path / "small")


@pytest.mark.skipif(bool(processor_lacks()), reason="this processor can't run it")
def test_a_damaged_file_is_an_error_and_not_a_crash(tmp_path):
    (tmp_path / "small.bin").write_bytes(b"not a model" * 100)
    with pytest.raises(WhisperUnavailableError):
        WhisperTranscriber(tmp_path / "small.bin")
