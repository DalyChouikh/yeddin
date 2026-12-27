"""The on-screen keyboard's keys, and what they do: pure logic, drawn by ``qml/Keyboard.qml``.

- Letters lie as on the country's own keyboards. The digits are always there, everything else is on a second page.
- A key acts for the place where the fingers met: the hand still moves a little while they are closed.
- Held for a moment, a letter offers its relatives (e: é è ê ë), as on a phone. Backspace goes on deleting instead.
- Shift counts for one letter; pressed twice, it stays.
"""

# ruff: noqa: RUF001 - the letters of other scripts are meant
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from yeddin.domain.ports import EditKey, TextField, TextOutput

type Box = tuple[int, int, int, int]  # left, top, right, bottom


class Kind(StrEnum):
    CHAR = "char"
    BACK = "back"
    ENTER = "enter"
    LEFT = "left"
    RIGHT = "right"
    SPACE = "space"
    SHIFT = "shift"
    PAGE = "page"  # letters, or signs
    LANGUAGE = "language"
    VOICE = "voice"


class Shift(IntEnum):
    OFF = 0
    ONCE = 1
    LOCKED = 2


@dataclass(frozen=True, slots=True)
class Key:
    kind: Kind
    text: str = ""  # what it types
    width: float = 1.0  # in letters
    more: str = ""  # its relatives, when held


@dataclass(frozen=True, slots=True)
class Layout:
    language: str  # ISO 639-1
    name: str  # on the space bar, in the language itself
    rows: tuple[str, str, str]
    more: Mapping[str, str] = field(default_factory=dict)
    comma: str = ","
    has_case: bool = True


_LATIN = {
    "a": "àâäáãåæ", "c": "ç", "e": "éèêë", "i": "îïíì", "n": "ñ", "o": "ôöóòõœ", "s": "ß", "u": "ùûüú", "y": "ÿý",
    "'": "’\"«»", "-": "_–",
}  # fmt: skip
LAYOUTS: dict[str, Layout] = {
    layout.language: layout
    for layout in (
        Layout("en", "English", ("qwertyuiop", "asdfghjkl'", "zxcvbnm-?@"), _LATIN),
        Layout("fr", "Français", ("azertyuiop", "qsdfghjklm'", "wxcvbnéèàç"), _LATIN),
        Layout(
            "ar",
            "العربية",
            ("ضصثقفغعهخحج", "شسيبلاتنمكط", "ذءؤرىةوزظد"),
            # ڨ, ڤ and پ write g, v and p in Tunisia and its neighbours.
            {"ا": "أإآٱ", "ي": "ئى", "ى": "ئي", "و": "ؤ", "ه": "ة", "ق": "ڨ", "ف": "ڤ", "ب": "پ", "ج": "چ", "ء": "ئؤ"},
            comma="،",
            has_case=False,
        ),
    )
}
_DIGITS = "1234567890"
_SIGNS = ("@#€$£%&*()", "-_+=/\\:;'\"", "!?«»<>[]{}")
_MORE_SIGNS = {
    "%": "‰", "-": "–—", "*": "×÷", "/": "|", "'": "’`´", "(": "[{", ")": "]}", "=": "≈≠", "€": "¥", "&": "§~^°",
}  # fmt: skip
_WIDTH = 11.5  # letters in the widest row


def _chars(row: str, more: Mapping[str, str]) -> list[Key]:
    return [Key(Kind.CHAR, c, more=more.get(c, "")) for c in row]


def rows_of(layout: Layout, *, signs: bool, voice: bool = False) -> list[list[Key]]:
    """The keys from top to bottom. Every row but those of letters alone is ``_WIDTH`` wide."""
    page, more = (_SIGNS, _MORE_SIGNS) if signs else (layout.rows, layout.more)
    third = _chars(page[2], more)
    if layout.has_case and not signs:
        third.insert(0, Key(Kind.SHIFT, width=_WIDTH - len(page[2])))
    stop = "؟!؛:" if layout.language == "ar" else "?!:;…"
    last = [
        Key(Kind.PAGE, "abc" if signs else "?#", 1.5),
        Key(Kind.LANGUAGE),
        *([Key(Kind.VOICE)] if voice else []),
        Key(Kind.CHAR, layout.comma),
        Key(Kind.SPACE, " ", 2.5 if voice else 3.5),
        Key(Kind.CHAR, ".", more=stop),
        Key(Kind.LEFT),
        Key(Kind.RIGHT),
        Key(Kind.ENTER, width=1.5),
    ]
    return [
        [*_chars(_DIGITS, {}), Key(Kind.BACK, width=1.5)],
        _chars(page[0], more),
        _chars(page[1], more),
        third,
        last,
    ]


_EDITS = {Kind.BACK: EditKey.BACKSPACE, Kind.ENTER: EditKey.ENTER, Kind.LEFT: EditKey.LEFT, Kind.RIGHT: EditKey.RIGHT}


class Typing:
    """Which page is shown, and what a key does. ``languages`` are those that its key goes through, ``voice`` those that
    can also be spoken."""

    def __init__(
        self, output: TextOutput, languages: tuple[str, ...], language: str, *, voice: frozenset[str] = frozenset()
    ) -> None:
        self._output, self._voice = output, voice
        self.languages = languages
        self.language = language if language in languages else languages[0]
        self.signs = False
        self.shift = Shift.OFF

    @property
    def layout(self) -> Layout:
        return LAYOUTS[self.language]

    def rows(self) -> list[list[Key]]:
        return rows_of(self.layout, signs=self.signs, voice=self.language in self._voice)

    def press(self, kind: Kind, text: str = "") -> None:
        """A key was pressed; ``text`` is what it writes in small letters."""
        match kind:
            case Kind.CHAR | Kind.SPACE:
                self._output.type(text if self.shift is Shift.OFF else text.upper())
                if self.shift is Shift.ONCE:
                    self.shift = Shift.OFF
            case Kind.SHIFT:
                self.shift = Shift((self.shift + 1) % 3)
            case Kind.PAGE:
                self.signs, self.shift = not self.signs, Shift.OFF
            case Kind.LANGUAGE:
                at = self.languages.index(self.language)
                self.language = self.languages[(at + 1) % len(self.languages)]
                self.signs, self.shift = False, Shift.OFF
            case _:
                self._output.tap(_EDITS[kind])


def languages_for(wanted: list[str]) -> tuple[str, ...]:
    """The keyboards on offer, those of the system's own languages (``wanted``, like "fr-TN") first."""
    own = dict.fromkeys(code for name in wanted if (code := name.replace("_", "-").split("-")[0].lower()) in LAYOUTS)
    return tuple(dict.fromkeys([*own, *LAYOUTS]))


def caret_was_clicked(caret: Box, before: Box | None, click: tuple[int, int], *, over_text: bool | None) -> bool:
    """Whether a click was one into the text field with the text cursor ``caret``, which is all that the program tells.
    ``before``: the text cursor before the click. ``over_text``: whether the mouse had the shape for text, if known."""
    if over_text:
        return True
    (left, top, right, bottom), (x, y) = caret, click
    line = bottom - top
    same_line = top - line / 2 <= y <= bottom + line / 2
    if caret != before:  # a program that has its own mouse shape there; a button that opens a field lies elsewhere
        return same_line or over_text is None
    return same_line and left - 2 * line <= x <= right + 2 * line  # further away there may be a button, like "Send"


def answer_to(field: TextField | None, click: tuple[int, int]) -> bool | None:
    """Whether a click opens the keyboard, closes it, or leaves it as it is (None). ``field`` is what the click left
    the system's keyboard in."""
    if field is None:
        return False
    # A button of the same program often leaves the keyboard in its text field.
    return True if not field or field.holds(*click) else None
