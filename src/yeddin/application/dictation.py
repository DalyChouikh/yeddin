"""Makes spoken words into text one would have typed: without "um", without words said twice.

Whisper leaves out most fillers itself, but not all. What is taken out here is only what is never meant:

- Sounds that are no word in that language. "Er" goes in English and stays in German, where it means "he".
- Small words said twice in a row ("I, I think the, the second"). "Very very" and "no, no" are meant, and stay.

Words that are fillers only sometimes ("like", "genre", "يعني") stay: taking out a word somebody meant is worse than
leaving one that they didn't.
"""

# ruff: noqa: RUF001 - the letters of other scripts, and the curly apostrophe, are meant
from __future__ import annotations

import re

_SOUNDS = {
    "en": r"u+[hm]+|h+m+|e+r+m*|e+h*m+",
    "fr": r"e+u+h+|h+e+u+|h+u*m+|e+h*m+|e+u+m+",
    "ar": r"[اأإ]?م{3,}|ه+م{2,}|[اأإ]{3,}ه*|e+u+h+|h+m+|u+h*m+",
}
_ANY_SOUND = r"h+m{2,}|m{3,}|[uäeö]+h+m+"  # "mm" stays: millimetres
#: Small words that are never right twice in a row. Left out are "gave her her book", "nous nous voyons", "so so"...
_SMALL = {
    "en": "i a an the to of in on at for with from by and or but if my your his its our their we you he she it "
    "they are were be would could this these those what when where who how because i'm it's",
    "fr": "je j' tu il elle on ils elles le la les l' un une des du de d' à au aux en dans sur pour par avec "
    "et ou mais que qu' qui mon ma mes ton ta tes son sa ses ce cette ces est sont c' c'est parce",
    "ar": "في من على الى إلى و ف ب ل أنا انا انت إنت هو هي احنا إحنا باش بش متاع إلي اللي هذا هذي أن ان إن",
}
#: No comma belongs after these, nor before those that lead on.
_LEADING = {*_SMALL["en"].split(), *_SMALL["fr"].split(), "so", "is", "was", "her", "nous", "vous", "si"}
_LED_ON = "a an the to of in on at for with from by that than un une des du de d à au aux en dans sur pour par que qu"
_COMMA = ",،"
_EDGE = r"(?<![\w'’-])", r"(?![\w'’-])"


def clean(text: str, language: str) -> str:
    """``text`` without its fillers. ``language`` is ISO 639-1."""
    said = " ".join(text.split())
    starts_big = said[:1].isupper()
    said = _without_sounds(said, language)
    said = _without_repeats(said, language)
    said = re.sub(rf"\s+([{_COMMA}.!?؟;:])", r"\1", said).strip(f" {_COMMA}")
    if not re.search(r"\w", said):
        return ""
    return said[0].upper() + said[1:] if starts_big else said


def _without_sounds(said: str, language: str) -> str:
    sound = f"(?:{_SOUNDS.get(language, _ANY_SOUND)}|{_ANY_SOUND})"
    dots = r"(?:\.{2,}|…)?"
    pattern = re.compile(
        rf"(?P<before>[{_COMMA}]?)\s*{_EDGE[0]}{sound}{_EDGE[1]}{dots}(?P<after>[{_COMMA}.!?؟]?)", re.IGNORECASE
    )

    def joint(found: re.Match[str]) -> str:
        before, after = found["before"], found["after"]
        if after and after not in _COMMA:
            # The filler ended a sentence, or was one of its own.
            ended = found.string[: found.start()].rstrip()[-1:] in ("", *".!?؟")
            return "" if ended else after
        pauses = before and (not after or _pauses(found.string[: found.start()], found.string[found.end() :]))
        return before if pauses else ""

    previous = ""
    while previous != said:
        previous, said = said, pattern.sub(joint, said, count=1)
    return said


def _pauses(before: str, after: str) -> bool:
    """Whether a comma belongs there without the filler too."""
    last, following = re.findall(r"[\w'’]+", before)[-1:], re.findall(r"[\w'’]+", after)[:1]
    if not last or not following:
        return False
    first = re.split(r"['’]", following[0].lower())[0]
    return last[0].lower() not in _LEADING and first not in _LED_ON.split() and not first[0].isdigit()


def _without_repeats(said: str, language: str) -> str:
    words = "|".join(sorted(map(re.escape, _SMALL.get(language, "").split()), key=len, reverse=True))
    if not words:
        return said
    some = rf"(?P<some>(?:{words})(?:\s+(?:{words})){{0,2}})"
    again = rf"(?:[{_COMMA}…-]*\.*\s+(?P=some))+"
    return re.sub(rf"{_EDGE[0]}{some}{again}{_EDGE[1]}", r"\g<some>", said, flags=re.IGNORECASE)
