"""Makes spoken words into text one would have typed: without "um", without words said twice.

The speech models write down everything. What is taken out here is only what is never meant:

- Sounds that are no word in that language. "Er" goes in English and stays in German, where it means "he".
- Small words said twice in a row ("I, I think the, the second"). "Very very" and "no, no" are meant, and stay.
- Beginnings said twice, when something follows ("can we can we meet"). "Thank you, thank you" is meant, and stays.
- The first letters of a word that is then said whole ("I th I think").

Words that are fillers only sometimes ("like", "genre", "يعني") stay: taking out a word somebody meant is worse than
leaving one that they didn't.
"""

# ruff: noqa: RUF001 - the letters of other scripts, and the curly apostrophe, are meant
from __future__ import annotations

import re

_SOUNDS = {
    "en": r"u+[hm]+|h+m+|e+r+m+|e+r|e+h*m+",
    "fr": r"e+u+h+|h+e+u+|h+u*m+|e+h*m+|e+u+m+",
    "ar": r"[اأإ]?م{3,}|ه+م{2,}|[اأإ]{3,}ه*|[أإ]|e+u+h+|h+m+|u+h*m+",
}
#: Fillers between two words. At the beginning, or alone, this one is a "yes" in Egypt.
_BETWEEN = {"ar": r"[اأآإ]+ه+"}
_ANY_SOUND = r"h+m{2,}|m{3,}|[uäeö]+h+m+"  # "mm" stays: millimetres
#: Small words that are never right twice in a row. Left out are "gave her her book", "told you you had", "I like it, it
#: is new", "nous nous voyons", "chez elle, elle", "so so"...
_SMALL = {
    "en": "i a an the to of in on at for with from by and or but if my your his its our their we he she "
    "they are were be would could this these those what when where who how because i'm it's",
    "fr": "je j' tu il on ils le la les l' un une des du de d' à au aux dans sur pour par avec "
    "et ou mais que qu' qui mon ma mes ton ta tes son sa ses ce cette ces sont c' c'est parce",
    "ar": "في من على مع الى إلى و ف ب ل أنا انا انت إنت هو هي احنا إحنا باش بش متاع إلي اللي هذا هذي أن ان إن",
}
#: With one of these, two to four words begin a sentence or a part of one.
_BEGINS = {
    "en": "i you he she we they it this that there can could will would do does did should is are was if when what how "
    "where who why because and but so or in on at to for with from of the a an my your his her our their i'm it's "
    "that's don't let's",
    "fr": "je tu il elle on nous vous ils elles ce ça c'est est peux peut si quand que qui où comment pourquoi parce "
    "et mais donc ou dans sur à au pour avec de du des le la les un une mon ma mes ton ta tes son sa ses notre votre "
    "j'ai j'aime il y",
}
#: What ends with these goes on and on on purpose: "again and again and again".
_ON_AND_ON = "and on or by after to again more et ou par après à encore plus"
#: Twice they are right around a comma: "come in, in time", "one for all, all for one".
_ENDING = "in on by are were be un une"
#: No comma belongs after these, nor before those that lead on.
_LEADING = {*_SMALL["en"].split(), *_SMALL["fr"].split(), "so", "is", "was", "her", "nous", "vous", "si"}
_LED_ON = "a an the to of in on at for with from by that than un une des du de d à au aux en dans sur pour par que qu"
_COMMA = ",،"
_HERE = "\0"  # stands where a capital letter was taken out
_EDGE = r"(?<![\w'’`-])", r"(?![\w'’-])"


def clean(text: str, language: str) -> str:
    """``text`` without its fillers. ``language`` is ISO 639-1."""
    said = " ".join(text.split())
    starts_big = said[:1].isupper()
    said = _without_sounds(said, language)
    if language in _BETWEEN:
        said = re.sub(rf"(?<=[\w{_COMMA}]\s)(?:{_BETWEEN[language]}[{_COMMA}]?\s+)+(?=\w)", "", said)
    said = _without_scraps(said)
    said = _without_repeats(said, language)
    said = _without_false_starts(said, language)
    # A sentence that began with a filler begins with the next word now.
    said = re.sub(rf"{_HERE}+([\s{_COMMA}]*)(\w?)", lambda m: m[1].replace(",", "") + m[2].upper(), said)
    close = f"{_COMMA}." if language == "fr" else f"{_COMMA}.!?؟;:"  # French has a space before the others
    said = re.sub(rf"\s+([{close}])", r"\1", said).strip(f" {_COMMA}")
    if not re.search(r"\w", said):
        return ""
    return said[0].upper() + said[1:] if starts_big else said


def continued(text: str, language: str) -> str:
    """``text`` as the rest of a sentence that had begun. The models write a capital after every pause; a small word
    never needs it there. Others may be names."""
    first = text.split(maxsplit=1)[0].lower().replace("’", "'").rstrip(_COMMA)
    begins = first.partition("'")[0]  # of "it's", "l'eau"
    small = {*_SMALL.get(language, "").split(), *_LED_ON.split()} & {first, begins, f"{begins}'"}
    return text[0].lower() + text[1:] if small and begins != "i" else text


def _without_sounds(said: str, language: str) -> str:
    said = re.sub(r"(?:^|(?<=[.!?…,]\s))[Mm]m+[,.…]*(?:\s+|$)", lambda m: _HERE if m[0][0] == "M" else "", said)
    sound = f"(?:{_SOUNDS.get(language, _ANY_SOUND)}|{_ANY_SOUND})"
    dots = r"(?:\.{2,}|…)?"
    pattern = re.compile(
        rf"(?P<before>[{_COMMA}]?)\s*{_EDGE[0]}(?P<sound>{sound}){_EDGE[1]}{dots}(?P<after>[{_COMMA}.]|\s?[!?؟]|)",
        re.IGNORECASE,
    )

    def joint(found: re.Match[str]) -> str:
        before, after = found["before"], found["after"].strip()
        here = _HERE if found["sound"][0].isupper() else ""
        if after and after not in _COMMA:
            # The filler ended a sentence, or was one of its own.
            ended = found.string[: found.start()].rstrip()[-1:] in ("", *".!?؟")
            return here if ended else after
        pauses = before and (not after or _pauses(found.string[: found.start()], found.string[found.end() :]))
        return before if pauses else here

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
    again = rf"(?:(?P<break>[{_COMMA}…-]|\.{{2,}})*\s+(?P=some))+"

    def once(found: re.Match[str]) -> str:
        *others, last = found["some"].lower().split()
        meant = (found["break"] and last in _ENDING.split()) or (others and last in _ON_AND_ON.split())
        return found[0] if meant else found["some"]

    return re.sub(rf"{_EDGE[0]}{some}{again}{_EDGE[1]}", once, said, flags=re.IGNORECASE)


def _without_scraps(said: str) -> str:
    said = re.sub(rf"{_EDGE[0]}([^\W\d_]{{1,4}})-\s+(?=\1)", "", said, flags=re.IGNORECASE)
    scrap = r"(?P<scrap>[bcdfghjklmnpqrstvwxz]{1,3})"  # no word has no vowel; "TV" and "5 m" stay
    said = re.sub(rf"{_EDGE[0]}(?P<word>\w+)\s+{scrap}\s+(?P=word)\s+(?=(?P=scrap)\w)", r"\g<word> ", said)
    return re.sub(rf"(?<![\w'’-])(?<!\d\s){scrap}\s+(?=(?P=scrap)[\w'’])", "", said)


def _without_false_starts(said: str, language: str) -> str:
    begins = "|".join(sorted(map(re.escape, _BEGINS.get(language, "").split()), key=len, reverse=True))
    if not begins:
        return said
    word = r"[\w'’]+"
    start = rf"{_EDGE[0]}(?P<start>(?:{begins})(?:\s+{word}){{1,3}}?)(?P<again>(?:\s+(?P=start))+)(?=\s+{word})"

    def once(found: re.Match[str]) -> str:
        words = found["start"].lower().split()
        meant = words[-1] in _ON_AND_ON.split() or len(set(words)) == 1
        return found[0] if meant else found["start"]

    return re.sub(start, once, said, flags=re.IGNORECASE)
