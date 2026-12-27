"""Speech is found, and cut into phrases."""

import numpy as np
import pytest

from yeddin.application.phrases import LONGEST_S, PAUSE_S, Phrases
from yeddin.domain.ports import RATE
from yeddin.infrastructure.bundled_models import load_speech_detector


class Loudness:
    """Whatever is loud is speech."""

    piece = 512

    def reset(self):
        pass

    def read(self, piece):
        return float(np.abs(piece).max() > 0.1)


def sound(*parts):
    """(seconds, loudness) after each other; the loudness is the sample's value."""
    return np.concatenate([np.full(round(seconds * RATE), level, np.float32) for seconds, level in parts])


def cut(samples, step=960, phrases=None):
    phrases = phrases or Phrases(Loudness())
    found = [phrase for at in range(0, len(samples), step) for phrase in phrases.hear(samples[at : at + step])]
    return found, phrases


def test_a_pause_ends_a_phrase():
    found, phrases = cut(sound((1, 0), (2, 0.5), (0.5, 0), (1, 0.6), (2, 0), (1, 0.7), (0.3, 0)))
    assert len(found) == 1  # half a second is no pause, and the second one hasn't ended
    assert len(found[0]) / RATE == pytest.approx(0.35 + 3.5 + 0.25, abs=0.1)
    assert found[0][0] == 0  # a little from before is kept
    assert phrases.speaking
    last = phrases.end()
    assert last.max() == pytest.approx(0.7)
    assert not phrases.speaking
    assert phrases.end() is None


def test_a_phrase_that_may_be_over_is_the_one_that_ends():
    phrases, found, early = Phrases(Loudness()), [], []
    samples = sound((0.5, 0), (1, 0.5), (0.5, 0), (1, 0.6), (PAUSE_S + 0.1, 0))
    for at in range(0, len(samples), 960):
        found += phrases.hear(samples[at : at + 960])
        if (perhaps := phrases.perhaps()) is not None:
            early.append(perhaps)
    assert len(early) == 2  # once in each pause
    assert len(early[0]) < len(early[1])
    assert np.array_equal(early[1], found[0])


def test_who_speaks_on_is_cut_at_the_next_breath():
    breath = (0.45, 0)
    found, _ = cut(sound((0.5, 0), (5, 0.5), breath, (5, 0.5), breath, (4, 0.5), breath, (3, 0.5), (1, 0)))
    assert [len(phrase) / RATE for phrase in found] == pytest.approx([15.5, 3.45], abs=0.1)


def test_a_knock_is_no_phrase():
    found, phrases = cut(sound((1, 0), (0.05, 0.9), (2, 0)))
    assert not found
    assert not phrases.speaking


def test_who_never_pauses_is_cut_before_whisper_stops_listening():
    found, _ = cut(sound((0.5, 0), (LONGEST_S + 5, 0.5), (PAUSE_S + 0.2, 0)))
    assert [round(len(phrase) / RATE) for phrase in found] == [28, 6]


def test_no_sample_is_lost_or_heard_twice():
    ramp = np.concatenate((np.zeros(RATE), np.linspace(0.2, 0.9, 3 * RATE), np.zeros(2 * RATE))).astype(np.float32)
    for step in (100, 960, 5000):
        (phrase,), _ = cut(ramp, step)
        spoken = phrase[phrase > 0]
        assert np.array_equal(spoken, ramp[ramp > 0])


def vowel(seconds, pitch=130.0):
    """A sung "ah": the pitch and its overtones, loud where a mouth makes them loud."""
    t = np.arange(round(seconds * RATE)) / RATE
    tones = np.arange(1, 40) * pitch
    loud = sum(np.exp(-(((tones - f) / w) ** 2)) for f, w in ((700, 130), (1220, 170), (2600, 250)))
    voice = sum(a * np.sin(2 * np.pi * f * t) for f, a in zip(tones, loud, strict=True))
    return (0.3 * voice / np.abs(voice).max()).astype(np.float32)


def test_the_detector_hears_a_voice_but_no_noise():
    detector = load_speech_detector()
    rng = np.random.default_rng(0)

    def sure(samples):
        detector.reset()
        return [detector.read(samples[at : at + 512]) for at in range(0, len(samples) - 511, 512)]

    noise = rng.normal(0, 0.05, 2 * RATE).astype(np.float32)
    assert max(sure(noise)) < 0.2
    assert max(sure(np.zeros(2 * RATE, np.float32))) < 0.2
    syllables = np.concatenate(
        [np.concatenate((vowel(0.2, p), np.zeros(1600, np.float32))) for p in (130, 145, 120, 150)]
    )
    assert max(sure(syllables + noise[: len(syllables)] / 20)) > 0.5
