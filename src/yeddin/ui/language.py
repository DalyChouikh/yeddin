"""The language of the interface. The code says everything in English; ``assets/words`` has the same in the others.

Whatever is shown goes through ``say``, in QML as ``Words.say``. A log stays English, and so do the texts that come from
the other layers until they are shown: a sentence with a number in it, like "Camera 2 could not be opened", is found by
its shape.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import unicodedata
from collections.abc import Iterable
from functools import cache
from pathlib import Path

from PySide6.QtCore import Property, QLocale, QObject, Signal, Slot
from PySide6.QtQml import QmlElement, QmlSingleton

log = logging.getLogger(__name__)

QML_IMPORT_NAME = "Yeddin"
QML_IMPORT_MAJOR_VERSION = 1

LANGUAGES = {"en": "English", "fr": "Français", "ar": "العربية"}
RIGHT_TO_LEFT = frozenset({"ar"})
_WORDS = Path(__file__).parent / "assets" / "words"
_VALUE = re.compile(r"%(\d)")
_TO_THE_LEFT = "\u200f"  # invisible: what follows is a sentence that runs from right to left


def wanted_languages() -> list[str]:
    """The user's languages as the system knows them, the preferred one first, like "fr-TN"."""
    if sys.platform == "darwin":
        from yeddin.infrastructure import mac

        return mac.languages()
    return list(QLocale.system().uiLanguages())


def language_for(chosen: str, wanted: Iterable[str]) -> str:
    """The one that was ``chosen``, else the first of the system's own (``wanted``, like "fr-TN") there is."""
    return next((code for w in (chosen, *wanted) if (code := re.split("[-_]", w.lower())[0]) in LANGUAGES), "en")


@cache
def words(language: str) -> dict[str, str]:
    """From the English text to the one in ``language``. A text may have places for values: %1, %2."""
    if language == "en":
        return {}
    table: dict[str, str] = json.loads((_WORDS / f"{language}.json").read_text(encoding="utf-8"))
    return table


@cache
def _shapes(language: str) -> list[tuple[re.Pattern[str], str]]:
    shapes = [(english, said) for english, said in words(language).items() if "%1" in english]
    shapes.sort(key=lambda shape: -len(shape[0]))  # the one that says most
    return [(re.compile(_VALUE.sub("(.+)", re.escape(english))), said) for english, said in shapes]


@cache
def _missing(language: str, text: str) -> None:
    log.warning("No words in %s for: %s", language, text)


def say(language: str, text: str, *values: object) -> str:
    """The English ``text`` in ``language``, with its ``values``."""
    said = words(language).get(text, text)
    if said is text and text and language != "en":
        for shape, its in _shapes(language):
            if found := shape.fullmatch(text):
                said, values = its, found.groups()
                break
        else:
            _missing(language, text)
    said = _VALUE.sub(lambda place: str(values[int(place[1]) - 1]), said) if values else said
    return _from_the_right(said) if language in RIGHT_TO_LEFT else said


def _from_the_right(said: str) -> str:
    """A line takes its direction from its first letter, which may be the Y of Yeddin."""
    directions = [way for c in said if (way := unicodedata.bidirectional(c)) in ("L", "R", "AL")]
    return _TO_THE_LEFT + said if "AL" in directions and directions[0] == "L" else said


@QmlElement
@QmlSingleton
class Translator(QObject):
    """For ``Words.qml``. When ``language`` changes, every text there is says itself again."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._language = "en"

    def speak(self, language: str) -> None:
        if language != self._language:
            self._language = language
            self.changed.emit()

    language = Property(str, lambda self: self._language, notify=changed)
    rightToLeft = Property(bool, lambda self: self._language in RIGHT_TO_LEFT, notify=changed)
    codes = Property(list, lambda _: list(LANGUAGES), constant=True)
    names = Property(list, lambda _: list(LANGUAGES.values()), constant=True)  # each in its own language

    @Slot(str, str, "QVariantList", result=str)
    def translate(self, language: str, text: str, values: list[object]) -> str:
        return say(language, text, *(int(v) if isinstance(v, float) and v.is_integer() else v for v in values))
