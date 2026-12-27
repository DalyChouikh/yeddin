"""From the microphone to the text, with a microphone, a detector and a speech model of paper."""

import threading
import time

import numpy as np
import pytest

from yeddin.application.phrases import PAUSE_S
from yeddin.application.voice_typing import Voice, VoiceTyping
from yeddin.domain.ports import RATE, MicrophoneError


class PaperMicrophone:
    def __init__(self):
        self.heard, self.open = None, False

    def start(self, heard):
        self.heard, self.open = heard, True

    def stop(self):
        self.open = False


class Loudness:
    piece = 512

    def reset(self):
        pass

    def read(self, piece):
        return float(np.abs(piece).max() > 0.1)


class PaperModel:
    """Gives one text after the other, and waits if told to."""

    def __init__(self, texts):
        self.texts, self.languages, self.may = list(texts), [], threading.Event()
        self.follows, self.followed, self.phrases = False, [], []
        self.may.set()
        self.busy = threading.Event()
        self.closed = 0

    def follow(self, speech, language):
        self.followed.append(speech)

    def read(self, speech, language):
        self.busy.set()
        assert self.may.wait(20)
        self.languages.append(language)
        self.phrases.append(speech)
        text = self.texts.pop(0)
        if isinstance(text, Exception):
            raise text
        return text

    def close(self):
        self.closed += 1


class Desk:
    def __init__(self, *texts):
        self.microphone, self.model = PaperMicrophone(), PaperModel(texts)
        self.states, self.written, self.off = [], [], threading.Event()
        self.loads, self.damaged, self.lingers = 0, False, 0.0
        self.arabic, self.arabic_loads = PaperModel(["واحد", "اثنان"]), 0
        self.voice = VoiceTyping(
            self.microphone,
            Loudness(),
            {"en": self.load, "fr": self.load, "ar": self.load_arabic},
            changed=self.changed,
            wrote=self.written.append,
            loudness=float,
        )

    def load(self):
        self.loads += 1
        if self.damaged:
            raise RuntimeError("no such file")
        return self.model

    def load_arabic(self):
        assert self.model.closed == self.loads  # never two of them in memory
        self.arabic_loads += 1
        return self.arabic

    def changed(self, state, problem):
        self.states.append((state, problem))
        if state is Voice.OFF:
            self.off.set()
            time.sleep(self.lingers)

    def say(self, *parts):
        for seconds, level in parts:
            for _ in range(round(seconds * RATE / 960)):
                self.microphone.heard(np.full(960, level, np.float32))

    def until(self, so):
        for _ in range(1000):
            if so():
                return
            time.sleep(0.01)
        raise AssertionError(f"{self.written} after {len(self.model.languages)} readings")

    def ends(self):
        assert self.off.wait(20)
        assert not self.microphone.open


def test_phrase_by_phrase_without_the_fillers():
    desk = Desk("Um, hello Sarah.", "I, I like it, uh.")
    desk.voice.start("en")
    desk.say((0.5, 0), (1, 0.5), (1.5, 0), (1, 0.5), (0.2, 0))
    desk.voice.stop()
    desk.ends()
    assert desk.written == ["Hello Sarah.", " I like it."]
    assert desk.model.languages == ["en", "en"]
    assert [state for state, _ in desk.states] == [Voice.LISTENING, Voice.WRITING, Voice.OFF]


def test_nothing_said_is_nothing_written_and_nothing_transcribed():
    desk = Desk()
    desk.voice.start("fr")
    desk.say((3, 0.01))
    desk.voice.stop()
    desk.ends()
    assert not desk.written
    assert not desk.model.languages


def test_only_a_filler_writes_nothing():
    desk = Desk("Hmm.", "Yes.")
    desk.voice.start("en")
    desk.say((0.5, 0.5), (1.5, 0), (0.5, 0.5))
    desk.voice.stop()
    desk.ends()
    assert desk.written == ["Yes."]


def test_what_comes_after_the_field_has_gone_is_not_written():
    desk = Desk("My secret.")
    desk.model.may.clear()
    desk.voice.start("en")
    desk.say((1, 0.5), (1.5, 0))
    assert desk.model.busy.wait(20)
    desk.voice.drop()
    desk.model.may.set()
    desk.ends()
    assert not desk.written


def test_a_forgotten_microphone_is_closed():
    desk = Desk()
    desk.voice.start("en")
    desk.say((21, 0.01))
    desk.ends()
    assert desk.states[-1] == (Voice.OFF, "")


def test_a_muted_microphone_is_told_from_a_quiet_room():
    for seconds, level, silent in ((3, 0, True), (3, 0.0001, False), (0.3, 0, False)):
        desk = Desk()
        desk.voice.start("en")
        desk.say((seconds, level))
        desk.voice.stop()
        desk.ends()
        assert bool(desk.states[-1][1]) == silent


def test_it_says_when_something_breaks_and_can_be_started_again():
    desk = Desk(RuntimeError("no memory"), "Again.")
    desk.voice.start("en")
    desk.say((1, 0.5), (1.5, 0))
    desk.ends()
    assert desk.states[-1][1]
    assert desk.voice.end()
    desk.off.clear()
    desk.voice.start("en")
    desk.say((1, 0.5))
    desk.voice.stop()
    desk.ends()
    assert desk.written == ["Again."]


def test_no_microphone_is_told_at_once():
    desk = Desk()

    def none(_):
        raise MicrophoneError("none")

    desk.microphone.start = none
    with pytest.raises(MicrophoneError):
        desk.voice.start("en")
    assert not desk.voice.busy


def test_it_listens_while_the_model_is_loaded_and_loads_it_once():
    desk = Desk("One.", "Two.", "Three.")
    for _ in range(2):
        desk.off.clear()
        desk.voice.start("en")
        desk.say((0.5, 0), (1, 0.5))
        desk.voice.stop()
        desk.ends()
    assert desk.written == ["One.", "Two."]
    assert desk.loads == 1
    desk.voice.close()
    desk.off.clear()
    desk.voice.start("en")
    desk.say((1, 0.5))
    desk.voice.stop()
    desk.ends()
    assert desk.loads == 2


def test_it_starts_again_as_soon_as_it_says_that_it_is_off():
    desk = Desk("One.", "Two.")
    desk.lingers = 0.2
    for _ in range(2):
        desk.off.clear()
        desk.voice.start("en")
        desk.say((0.5, 0), (1, 0.5))
        desk.voice.stop()
        desk.ends()
    assert desk.written == ["One.", "Two."]


def test_a_damaged_model_is_said():
    desk = Desk()
    desk.damaged = True
    desk.voice.start("en")
    desk.ends()
    assert desk.states[-1] == (Voice.OFF, "Voice typing doesn't start")


def test_what_was_read_during_the_pause_is_written_when_the_pause_is_over():
    desk = Desk("One.", "Two.")
    desk.voice.start("en")
    desk.say((1, 0.5), (PAUSE_S + 0.1, 0))  # now it knows that reading is quick
    desk.until(lambda: desk.written == ["One."])
    desk.say((1, 0.5), (0.45, 0))
    desk.until(lambda: len(desk.model.languages) == 2)
    assert desk.written == ["One."]  # more could be said
    desk.say((PAUSE_S, 0))
    desk.until(lambda: desk.written == ["One.", " Two."])
    desk.voice.stop()
    desk.ends()
    assert len(desk.model.languages) == 2  # read once


def test_what_was_read_too_early_is_forgotten():
    desk = Desk("One.", "Two", "Two and three.")
    desk.voice.start("en")
    desk.say((1, 0.5), (PAUSE_S + 0.1, 0))
    desk.until(lambda: desk.written)
    desk.say((1, 0.5), (0.45, 0))
    desk.until(lambda: len(desk.model.languages) == 2)
    desk.say((1, 0.5), (0.2, 0))
    desk.voice.stop()
    desk.ends()
    assert desk.written == ["One.", " Two and three."]


def test_a_model_that_can_follows_the_phrase_while_it_is_said():
    desk = Desk("One.", "Two.")
    model = desk.model
    model.follows = True
    desk.voice.start("en")
    for written in (["One."], ["One.", " Two."]):
        already = len(model.followed)
        desk.say((1, 0.5))
        desk.until(lambda already=already: len(model.followed) > already)  # though more is still to come
        desk.say((0.45, 0), (0.3, 0.5), (PAUSE_S + 0.1, 0))
        desk.until(lambda written=written: desk.written == written)
    desk.voice.stop()
    desk.ends()
    assert len(model.phrases) == 2  # nothing is read in vain
    for early in model.followed:
        assert any(np.array_equal(early, phrase[: len(early)]) for phrase in model.phrases)


def test_the_language_changes_while_the_microphone_is_open():
    desk = Desk("Um, hello.", "Euh, bonjour.", "Again.")
    desk.voice.start("en")
    desk.say((1, 0.5), (0.2, 0))  # what was said before the key is still English, though its pause isn't over
    desk.voice.change("fr")
    desk.say((0.5, 0), (1, 0.5), (PAUSE_S + 0.1, 0))
    desk.until(lambda: desk.written == ["Hello.", " Bonjour."])
    assert desk.loads == 1  # the same model knows both
    desk.voice.change("ar")
    desk.say((0.5, 0), (1, 0.5), (PAUSE_S + 0.1, 0))
    desk.until(lambda: desk.written[2:] == [" واحد"])
    desk.voice.change("en")
    desk.say((0.5, 0), (1, 0.5))
    desk.voice.stop()
    desk.ends()
    assert desk.written[3:] == [" Again."]
    assert desk.model.languages == ["en", "fr", "en"]
    assert desk.arabic.languages == ["ar"]
    assert (desk.loads, desk.arabic_loads, desk.arabic.closed) == (2, 1, 1)


def test_a_language_that_is_only_passed_loads_nothing():
    desk = Desk("Bonjour.", "Salut.")
    desk.voice.start("fr")
    desk.say((0.5, 0), (1, 0.5), (PAUSE_S + 0.1, 0))
    desk.voice.change("ar")
    desk.say((2, 0.01))
    desk.voice.change("en")
    desk.voice.change("fr")
    desk.say((0.5, 0), (1, 0.5))
    desk.voice.stop()
    desk.ends()
    assert desk.written == ["Bonjour.", " Salut."]
    assert (desk.loads, desk.arabic_loads) == (1, 0)


def test_what_is_said_in_a_language_without_a_model_is_not_written():
    desk = Desk("One.", "Two.")
    desk.voice.start("en")
    desk.say((1, 0.5), (PAUSE_S + 0.1, 0))
    desk.voice.change("")
    desk.say((3, 0.5), (1, 0))
    desk.voice.change("en")
    desk.say((1, 0.5), (PAUSE_S + 0.1, 0))
    desk.until(lambda: desk.written == ["One.", " Two."])
    desk.voice.change("")
    desk.say((21, 0.5))  # whoever goes on speaking has forgotten the microphone too
    desk.ends()
    assert desk.states[-1] == (Voice.OFF, "")
