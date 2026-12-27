"""From the microphone to the text, with a microphone, a detector and a Whisper of paper."""

import threading

import numpy as np
import pytest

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


class PaperWhisper:
    """Writes how loud the phrase was, in tenths, and waits if told to."""

    def __init__(self, texts):
        self.texts, self.languages, self.may = list(texts), [], threading.Event()
        self.may.set()
        self.busy = threading.Event()

    def read(self, speech, language):
        self.busy.set()
        assert self.may.wait(20)
        self.languages.append(language)
        text = self.texts.pop(0)
        if isinstance(text, Exception):
            raise text
        return text

    def close(self):
        pass


class Desk:
    def __init__(self, *texts):
        self.microphone, self.whisper = PaperMicrophone(), PaperWhisper(texts)
        self.states, self.written, self.off = [], [], threading.Event()
        self.voice = VoiceTyping(
            self.microphone, Loudness(), self.whisper, changed=self.changed, wrote=self.written.append, loudness=float
        )

    def changed(self, state, problem):
        self.states.append((state, problem))
        if state is Voice.OFF:
            self.off.set()

    def say(self, *parts):
        for seconds, level in parts:
            for _ in range(round(seconds * RATE / 960)):
                self.microphone.heard(np.full(960, level, np.float32))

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
    assert desk.whisper.languages == ["en", "en"]
    assert [state for state, _ in desk.states] == [Voice.LISTENING, Voice.WRITING, Voice.OFF]


def test_nothing_said_is_nothing_written_and_nothing_transcribed():
    desk = Desk()
    desk.voice.start("fr")
    desk.say((3, 0.01))
    desk.voice.stop()
    desk.ends()
    assert not desk.written
    assert not desk.whisper.languages


def test_only_a_filler_writes_nothing():
    desk = Desk("Hmm.", "Yes.")
    desk.voice.start("en")
    desk.say((0.5, 0.5), (1.5, 0), (0.5, 0.5))
    desk.voice.stop()
    desk.ends()
    assert desk.written == ["Yes."]


def test_what_comes_after_the_field_has_gone_is_not_written():
    desk = Desk("My secret.")
    desk.whisper.may.clear()
    desk.voice.start("en")
    desk.say((1, 0.5), (1.5, 0))
    assert desk.whisper.busy.wait(20)
    desk.voice.drop()
    desk.whisper.may.set()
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
