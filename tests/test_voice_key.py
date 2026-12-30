"""The microphone key and the speech models that it needs: the question before the download, and what they say."""

import threading

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop

from yeddin.application.voice_typing import Voice
from yeddin.domain.ports import MicrophoneError
from yeddin.infrastructure.model_store import DiskFullError
from yeddin.ui.language import say
from yeddin.ui.packs import Packs
from yeddin.ui.voice import VoiceKey


class PaperTyping:
    def __init__(self, tell):
        self.tell, self.languages, self.dropped, self.closed = tell, [], False, 0
        self.works = True

    def start(self, language):
        if not self.works:
            raise MicrophoneError("none")
        self.languages.append(language)
        self.tell(Voice.LISTENING, "")

    def change(self, language):
        self.languages.append(language)

    def stop(self):
        self.tell(Voice.WRITING, "")
        self.tell(Voice.OFF, "")

    def drop(self):
        self.dropped = True
        self.tell(Voice.OFF, "")

    def end(self):
        self.drop()
        return True

    def close(self):
        self.closed += 1


class PaperModel:
    """A speech model that is downloaded as soon as ``may`` is set."""

    def __init__(self, megabytes):
        self.megabytes = megabytes
        self.there, self.problem = False, None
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

    def remove(self):
        self.there = False


@pytest.fixture
def speech():
    return PaperModel(33)


@pytest.fixture
def french():
    return PaperModel(32)


@pytest.fixture
def arabic():
    return PaperModel(31)


@pytest.fixture
def packs(speech, french, arabic):
    app = QCoreApplication.instance() or QCoreApplication([])
    made = Packs({"en": speech, "fr": french, "ar": arabic})
    yield made
    made.end()
    speech.may.set()
    arabic.may.set()
    app.processEvents()


@pytest.fixture
def key(packs):
    made = VoiceKey(packs, "en", lambda _, *, changed, **others: PaperTyping(changed))
    yield made
    made.end()


def until(so):
    for _ in range(400):
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if so():
            return
        threading.Event().wait(0.01)
    raise AssertionError("it doesn't come")


def goes(key, state):
    until(lambda: key.state == state)


def test_nothing_is_downloaded_before_the_user_agrees(key, packs, speech):
    key.press()
    assert (key.state, key.pack.name, key.pack.megabytes, speech.downloads) == ("asking", "English", 33, 0)
    key.give_up()
    assert (key.state, key.pack.state, speech.downloads) == ("off", "missing", 0)
    key.press()
    key.download()
    assert (key.state, key.pack.state) == ("off", "loading")
    until(lambda: key.pack.progress == 0.5)
    key.press()  # there is nothing to ask any more
    assert key.state == "off"
    speech.may.set()
    until(lambda: key.pack.state == "there")
    assert key.state == "off"  # the microphone doesn't open by itself, however long it took
    key.press()
    goes(key, "listening")
    assert key._typing.languages == ["en"]
    assert speech.downloads == 1


def test_pressed_again_it_stops(key, speech):
    speech.there = True
    key.press()
    goes(key, "listening")
    key.press()
    goes(key, "off")
    assert not key.problem


def test_the_keyboard_goes_and_so_does_the_microphone(key, speech):
    speech.there = True
    key.press()
    goes(key, "listening")
    key.drop()
    goes(key, "off")
    assert key._typing.dropped


def test_it_stops_and_says_so_if_what_is_said_cannot_be_typed(key, speech):
    speech.there = True
    key.press()
    goes(key, "listening")
    key.complain("Your keyboard layout can't type this")
    goes(key, "off")
    assert key._typing.dropped
    assert key.problem == "Your keyboard layout can't type this"


def test_it_follows_the_keyboards_language_while_it_listens(key, speech, french, arabic):
    speech.there = french.there = arabic.there = True
    key.change("ar")
    key.press()
    goes(key, "listening")
    for language in ("en", "fr", "ar"):
        key.change(language)
    assert key.state == "listening"
    assert key._typing.languages == ["ar", "en", "fr", "ar"]


def test_a_language_that_was_not_downloaded_is_only_passed(key, speech, french, arabic):
    speech.there = french.there = True
    key.press()
    goes(key, "listening")
    key.change("ar")
    assert (key.state, key.deaf) == ("listening", True)
    key.change("fr")
    assert (key.state, key.deaf) == ("listening", False)
    assert key._typing.languages == ["en", "", "fr"]
    key.change("ar")
    key.press()  # and here it is wanted
    goes(key, "asking")
    assert key.pack.name == "Arabic"
    key.download()
    key.change("en")
    key.press()  # meanwhile, English is spoken
    goes(key, "listening")
    key.change("ar")
    assert key.deaf
    arabic.may.set()
    until(lambda: not key.deaf)
    assert key._typing.languages[-3:] == ["en", "", "ar"]


def test_a_download_that_was_stopped_ends(packs, speech, arabic):
    ended = []
    packs.finished.connect(lambda *what: ended.append(what))
    western, _, eastern = packs.packs
    western.download()
    eastern.download()
    until(lambda: packs.share == 0.5)
    western.stop()
    assert (western.state, eastern.state) == ("missing", "loading")
    threading.Event().wait(0.2)
    speech.may.set()
    arabic.may.set()
    until(lambda: eastern.state == "there")
    assert (western.state, speech.there, packs.share) == ("missing", False, None)
    assert ended == [("Arabic", "")]


def test_a_download_that_waits_can_be_stopped_and_begun_again(packs, speech):
    pack = packs.packs[0]
    pack._quiet.setInterval(30)
    pack.download()
    until(lambda: pack.waiting and pack.progress == 0.5)  # on a slow computer it waits before the first bytes too
    assert (pack.state, packs.waiting) == ("loading", True)
    pack.stop()
    assert (pack.state, pack.waiting, packs.waiting) == ("missing", False, False)
    pack._quiet.setInterval(60_000)
    pack.download()
    until(lambda: pack.progress == 0.5)
    assert not pack.waiting
    speech.may.set()
    until(lambda: pack.state == "there")
    assert (pack.waiting, pack._quiet.isActive()) == (False, False)


def test_it_can_be_removed_also_while_it_is_used(key, packs, speech):
    speech.there = True
    key.press()
    goes(key, "listening")
    packs.packs[0].remove()
    goes(key, "off")
    assert (key.pack.state, key._typing.dropped, key._typing.closed) == ("missing", True, 1)
    key.press()
    assert key.state == "asking"


def test_it_says_what_is_wrong(key, packs, speech):
    ended = []
    packs.finished.connect(lambda *what: ended.append(what))
    speech.problem = OSError("no route")
    speech.may.set()
    key.press()
    key.download()
    until(lambda: ended)
    assert (ended, key.pack.state, key.pack.problem) == (
        [("English", "No connection. What has arrived is kept.")],
        "missing",
        "No connection. What has arrived is kept.",
    )
    speech.problem = DiskFullError("100 MB are free", 233_000_000)
    key.pack.download()
    until(lambda: len(ended) == 2)
    assert key.pack.problem == "Not enough room on the disk. 233 MB have to be free."
    assert "233" in say("ar", key.pack.problem)
    speech.problem, speech.there = None, True
    key.press()
    goes(key, "listening")
    key.press()
    goes(key, "off")
    key._typing.works = False
    key.press()
    goes(key, "off")
    assert key.problem == "No microphone"
