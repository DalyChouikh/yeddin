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
        ("ar", "مشينا آه، نلعب اه أه في البحر", "مشينا نلعب في البحر"),  # noqa: RUF001
        # what the speech models write
        ("en", "Um it is cold. Really cold. Uh hey Tom. Uh I saw it.", "It is cold. Really cold. Hey Tom. I saw it."),
        (
            "en",
            "Mm can we can we come at uh four, uh in front of of the shop?",
            "Can we come at four, in front of the shop?",
        ),
        ("en", "I th I think I think the first one is better.", "I think the first one is better."),
        ("en", "You know you know the way so uh like tell me.", "You know the way so like tell me."),
        ("en", "It costs like 30 euros and um s send me a m message.", "It costs like 30 euros and send me a message."),
        ("en", "Th- this is it.", "This is it."),
        ("fr", "Euh je pense je pense que c'est c'est loin.", "Je pense que c'est loin."),
        ("fr", "Mm, d d'accord.", "D'accord."),
        ("fr", "Hum ! Bonjour.", "Bonjour."),
        ("ar", "أ نحب نمشي مع مع خويا", "نحب نمشي مع خويا"),
        ("en", "Mm.", ""),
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
        ("en", "It rained again and again and again."),
        ("en", "Thank you, thank you. Come on, come on!"),
        ("en", "You are who you are and they do what they do."),
        ("en", "It is 3 m by 5 m, on TV."),
        ("en", "Bye bye bye bye."),
        ("en", "She likes you, you are very fond of her, and I told you you had won."),
        ("en", "I looked at it. It was new. If you want it, it is yours."),
        ("en", "He came in, in time, and by and by he tried again and again and won."),
        ("de", "Er kommt um acht."),
        ("fr", "Il a eu un œuf, tu vois."),
        ("fr", "Nous nous voyons demain."),
        ("fr", "Quant à elle, elle rit. MM. Durand et Petit aussi."),
        ("fr", "Un pour tous, tous pour un, un pour tous."),
        ("fr", "Tu viens ? Oui ! Une chose : à huit heures."),
        ("ar", "يعني نحب نمشي"),
        ("ar", "آه، نحب نمشي"),  # "yes"
        ("ar", "آه"),
        ("ja", "東京は晴れです。"),
    ],
)
def test_words_that_are_meant_stay(language, said):
    assert clean(said, language) == said
