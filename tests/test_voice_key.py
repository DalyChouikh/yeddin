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


class PaperModel:
    """A speech model that is downloaded as soon as ``may`` is set."""

    def __init__(self, megabytes):
        self.megabytes = megabytes
        self.there, self.problem, self.made = False, None, None
        self.may = threading.Event()
        self.downloads = 0

    def is_there(self):
        return self.there

    def download(self, progress):
        self.downloads += 1
        while not self.may.wait(0.01):
            progress(1, 2)
        if self.problem:
            raise self.problem
        self.there = True

    def typing(self, *, changed, wrote, loudness):
        self.made = PaperTyping(changed)
        return self.made


@pytest.fixture
def speech():
    return PaperModel(671)


@pytest.fixture
def arabic():
    return PaperModel(682)


@pytest.fixture
def key(speech, arabic):
    app = QCoreApplication.instance() or QCoreApplication([])
    made = VoiceKey(lambda: {"en": speech, "fr": speech, "ar": arabic})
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
    assert (key.state, speech.downloads) == ("asking", 0)
    key.give_up()
    assert (key.state, speech.downloads) == ("off", 0)
    key.press("fr")
    key.download()
    until(key, "loading")
    while key.progress != 0.5:
        QCoreApplication.processEvents()
    speech.may.set()
    until(key, "off")  # the microphone doesn't open by itself, however long it took
    assert speech.made is None
    key.press("fr")
    until(key, "listening")
    assert speech.made.languages == ["fr"]
    assert speech.downloads == 1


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
    until(key, "listening")
    key.drop()
    until(key, "off")
    assert speech.made.dropped


def test_it_stops_and_says_so_if_what_is_said_cannot_be_typed(key, speech):
    speech.there = True
    key.press("en")
    until(key, "listening")
    key.complain("Your keyboard layout can't type this")
    until(key, "off")
    assert speech.made.dropped
    assert key.problem == "Your keyboard layout can't type this"


def test_every_language_has_its_own_model(key, speech, arabic):
    speech.there = True
    key.press("en")
    until(key, "listening")
    first = speech.made
    key.press("en")
    key.press("fr")
    until(key, "listening")
    assert speech.made is first
    assert first.languages == ["en", "fr"]
    key.press("fr")
    until(key, "off")
    key.press("ar")
    assert (key.state, key.megabytes) == ("asking", 682)
    assert not first.closed
    key.give_up()
    arabic.there = True
    key.press("ar")
    until(key, "listening")
    assert arabic.made.languages == ["ar"]
    assert first.closed  # never two of them in memory


def test_a_download_that_was_given_up_ends(key, speech):
    key.press("en")
    key.download()
    until(key, "loading")
    key.give_up()
    threading.Event().wait(0.2)
    speech.may.set()
    QCoreApplication.processEvents()
    assert key.state == "off"
    assert not speech.there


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
    speech.made.works = False
    key.press("en")
    until(key, "off")
    assert key.problem == "No microphone"
