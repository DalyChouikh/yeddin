"""Spoken text without its fillers."""

import pytest

from yeddin.application.dictation import clean


@pytest.mark.parametrize(
    ("language", "said", "typed"),
    [
        ("en", "Um, weather in Tunis tomorrow.", "Weather in Tunis tomorrow."),
        ("en", "Can we, hmm, meet at three, uh, in the library?", "Can we meet at three in the library?"),
        ("en", "Hi Sarah, uh, I watched the video.", "Hi Sarah, I watched the video."),
        ("en", "Open the settings, and, ehm, send me a screenshot.", "Open the settings, and send me a screenshot."),
        ("en", "It was, uh, 5 o'clock.", "It was 5 o'clock."),
        ("en", "Um. Hello. Uh. How are you?", "Hello. How are you?"),
        ("en", "That is hard, um.", "That is hard."),
        ("fr", "Euh, il a dit, euh, que c'est, c'est bien.", "Il a dit que c'est bien."),
        ("fr", "On va à la, à la plage.", "On va à la plage."),
        ("de", "Er kommt morgen, ähm.", "Er kommt morgen."),
        ("ar", "اممم نحب نمشي للبحر", "نحب نمشي للبحر"),
        ("en", "Hmm.", ""),
        ("en", "", ""),
    ],
)
def test_fillers_go(language, said, typed):
    assert clean(said, language) == typed


@pytest.mark.parametrize(
    ("language", "said"),
    [
        ("en", "The hummus is under the umbrella."),
        ("en", "No, no, it is very very good."),
        ("en", "I know that that is hard."),
        ("en", "The screw is 3 mm long."),
        ("en", "I like it, I gave her her book, and it was so so."),
        ("en", "What it is is a can can."),
        ("de", "Er kommt um acht."),
        ("fr", "Il a eu un œuf, tu vois."),
        ("fr", "Nous nous voyons demain."),
        ("ar", "يعني نحب نمشي"),
        ("ja", "東京は晴れです。"),
    ],
)
def test_words_that_are_meant_stay(language, said):
    assert clean(said, language) == said
