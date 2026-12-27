"""The microphone key: the question before the download, and what it says."""

import threading

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop

from yeddin.application.voice_typing import Voice
from yeddin.domain.ports import MicrophoneError
from yeddin.ui.voice import VoiceKey


class PaperTyping:
    def __init__(self, tell):
        self.tell, self.languages, self.dropped, self.closed = tell, [], False, False
        self.works = True

    def start(self, language):
        if not self.works:
            raise MicrophoneError("none")
        self.languages.append(language)
        self.tell(Voice.LISTENING, "")

    def stop(self):
        self.tell(Voice.WRITING, "")
        self.tell(Voice.OFF, "")

    def drop(self):
        self.dropped = True
        self.tell(Voice.OFF, "")

    def end(self):
        return True

    def close(self):
        self.closed = True


class PaperSpeech:
    possible, megabytes = True, 264

    def __init__(self):
        self.there, self.problem, self.typing = False, None, None
        self.may = threading.Event()
        self.built = 0

    def is_there(self):
        return self.there

    def build(self, progress, *, changed, wrote, loudness):
        self.built += 1
        while not self.may.wait(0.01):
            progress(1, 2)
        if self.problem:
            raise self.problem
        self.typing = PaperTyping(changed)
        return self.typing


@pytest.fixture
def speech():
    return PaperSpeech()


@pytest.fixture
def key(speech):
    app = QCoreApplication.instance() or QCoreApplication([])
    made = VoiceKey(lambda: speech)
    yield made
    speech.may.set()
    made.end()
    app.processEvents()


def until(key, state):
    for _ in range(400):
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if key.state == state:
            return
        threading.Event().wait(0.01)
    raise AssertionError(f"{key.state} instead of {state}")


def test_nothing_is_downloaded_before_the_user_agrees(key, speech):
    key.press("fr")
    assert (key.state, speech.built) == ("asking", 0)
    key.give_up()
    assert (key.state, speech.built) == ("off", 0)
    key.press("fr")
    key.download()
    until(key, "loading")
    while key.progress != 0.5:
        QCoreApplication.processEvents()
    speech.may.set()
    until(key, "off")  # the microphone doesn't open by itself, however long it took
    assert not speech.typing.languages
    key.press("fr")
    until(key, "listening")
    assert speech.typing.languages == ["fr"]
    assert speech.built == 1


def test_pressed_again_it_stops(key, speech):
    speech.there = True
    speech.may.set()
    key.press("en")
    until(key, "listening")
    key.press("en")
    until(key, "off")
    assert not key.problem


def test_the_keyboard_goes_and_so_does_the_microphone(key, speech):
    speech.there = True
    key.press("en")
    assert key.state == "opening"
    key.drop()  # before it was ready
    speech.may.set()
    threading.Event().wait(0.1)
    QCoreApplication.processEvents()
    assert key.state == "off"
    assert speech.typing is None or speech.typing.closed
    key.press("en")
    until(key, "listening")
    key.drop()
    until(key, "off")
    assert speech.typing.dropped


def test_it_says_what_is_wrong(key, speech):
    speech.problem = OSError("no route")
    speech.may.set()
    key.press("en")
    key.download()
    until(key, "off")
    assert key.problem == "No connection"
    speech.problem, speech.there = None, True
    key.press("en")
    until(key, "listening")
    assert not key.problem
    key.press("en")
    until(key, "off")
    speech.typing.works = False
    key.press("en")
    until(key, "off")
    assert key.problem == "No microphone"
