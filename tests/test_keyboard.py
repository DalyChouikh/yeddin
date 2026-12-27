"""The keyboard on the screen: its keys, when it comes and where it goes, and typing into another program with it."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect, Qt

from yeddin.application.keyboard import (
    LAYOUTS,
    Kind,
    Shift,
    Typing,
    answer_to,
    caret_was_clicked,
    languages_for,
    rows_of,
)
from yeddin.domain.ports import EditKey, TextField
from yeddin.ui.keyboard import Watcher, place_for


class Paper:
    """What was typed."""

    def __init__(self):
        self.text = ""
        self.keys = []

    def type(self, text):
        self.text += text

    def tap(self, key):
        self.keys.append(key)

    def close(self): ...


@pytest.fixture
def paper():
    return Paper()


def typing(paper, language="en"):
    return Typing(paper, tuple(LAYOUTS), language)


# ------------------------------------------------------------------------------------------------- the keys
def test_every_letter_of_the_three_languages_is_there():
    alphabets = {
        "en": "abcdefghijklmnopqrstuvwxyz",
        "fr": "abcdefghijklmnopqrstuvwxyzàâäæçéèêëîïôœùûüÿ",
        "ar": "ابتثجحخدذرزسشصضطظعغفقكلمنهويءأإآؤئةىڨڤپ",
    }
    for language, letters in alphabets.items():
        keys = [k for row in rows_of(LAYOUTS[language], signs=False) for k in row]
        reach = {k.text for k in keys} | {c for k in keys for c in k.more}
        assert set(letters) <= reach, language


@pytest.mark.parametrize("signs", [False, True])
@pytest.mark.parametrize("language", LAYOUTS)
def test_no_row_is_wider_than_the_keyboard_and_no_key_is_there_twice(language, signs):
    rows = rows_of(LAYOUTS[language], signs=signs)
    assert max(sum(k.width for k in row) for row in rows) == 11.5
    chars = [k.text for row in rows for k in row if k.kind is Kind.CHAR]
    assert len(chars) == len(set(chars))


def test_shift_counts_for_one_letter_and_twice_for_all(paper):
    keys = typing(paper)
    keys.press(Kind.SHIFT)
    for c in "ab":
        keys.press(Kind.CHAR, c)
    keys.press(Kind.SHIFT)
    keys.press(Kind.SHIFT)
    for c in "cd":
        keys.press(Kind.CHAR, c)
    assert (paper.text, keys.shift) == ("AbCD", Shift.LOCKED)
    keys.press(Kind.SHIFT)
    assert keys.shift is Shift.OFF


def test_the_other_keys(paper):
    keys = typing(paper)
    for kind in (Kind.BACK, Kind.ENTER, Kind.LEFT, Kind.RIGHT):
        keys.press(kind)
    assert paper.keys == [EditKey.BACKSPACE, EditKey.ENTER, EditKey.LEFT, EditKey.RIGHT]
    keys.press(Kind.SHIFT)
    keys.press(Kind.PAGE)
    assert (keys.signs, keys.shift) == (True, Shift.OFF)
    keys.press(Kind.LANGUAGE)
    assert (keys.language, keys.signs) == ("fr", False)


def test_the_systems_own_languages_come_first():
    assert languages_for(["fr-TN", "ar_TN", "de-DE"]) == ("fr", "ar", "en")
    assert languages_for(["de-DE"]) == ("en", "fr", "ar")
    assert Typing(Paper(), ("fr", "en"), "").language == "fr"
    assert Typing(Paper(), ("fr", "en"), "en").language == "en"


# ------------------------------------------------------------------------------------------ when, and where
def test_what_a_click_does_to_the_keyboard():
    field = TextField(100, 100, 300, 130)
    assert answer_to(field, (150, 110)) is True
    assert answer_to(TextField(), (5, 5)) is True  # it doesn't say where it is
    assert answer_to(None, (150, 110)) is False
    assert answer_to(field, (500, 500)) is None  # a button that leaves the keyboard in the field


def test_it_lies_at_the_bottom_unless_that_was_clicked():
    area = QRect(0, 0, 1536, 824)
    assert place_for((898, 337), area, QPoint(300, 200)) == QPoint(319, 473)
    assert place_for((898, 337), area, QPoint(300, 600)) == QPoint(319, 14)
    in_the_taskbar = QPoint(300, 850)
    assert place_for((898, 337), area, in_the_taskbar) == QPoint(319, 473)
    beside = QRect(1536, 0, 1920, 1040)
    assert beside.contains(QRect(place_for((898, 337), beside, QPoint(1600, 1000)), beside.size() / 4))


FIELD = (100, 200, 101, 220)  # its text cursor


@pytest.mark.parametrize(
    ("before", "click", "over_text", "clicked"),
    [
        (None, (400, 210), True, True),
        (FIELD, (400, 500), True, True),  # the empty part of a large field that already had the keyboard
        (None, (400, 210), False, True),  # a field where the mouse keeps its arrow
        (FIELD, (110, 215), False, True),
        (FIELD, (400, 210), False, False),  # "Send", beside the field
        (None, (400, 500), False, False),  # "Reply", which opens a field elsewhere
        ((100, 300, 101, 320), (400, 500), None, True),  # no mouse to be seen
        (FIELD, (400, 500), None, False),
    ],
)
def test_a_click_into_a_field_is_told_by_its_text_cursor_and_the_mouse(before, click, over_text, clicked):
    assert caret_was_clicked(FIELD, before, click, over_text=over_text) is clicked


class Fields:
    def __init__(self, *answers):
        self.answers, self.asked, self.ended = list(answers), 0, False
        self.prepared = False
        self.thread = threading.get_ident()

    def cursor(self):
        return 10, 10

    def prepare(self):
        self.prepared = True

    def focused(self):
        assert threading.get_ident() == self.thread
        self.asked += 1
        return self.answers.pop(0) if self.answers else None

    def close(self):
        self.ended = True


def watch(fields_for, clicks=1):
    heard = []
    watcher = Watcher(fields_for)
    watcher.answered.connect(heard.append, type=Qt.ConnectionType.DirectConnection)
    watcher.start()
    for _ in range(clicks):
        watcher.ask()
    time.sleep(0.9)
    assert watcher.end()
    return heard


def test_a_slow_program_is_asked_again():
    made = []

    def build():
        made.append(Fields(None, TextField()))
        return made[0]

    assert watch(build) == [True]
    assert (made[0].asked, made[0].prepared, made[0].ended) == (2, True, True)


def test_a_field_that_gets_the_keyboard_late_is_noticed():
    """At first, the program still names the one that had it before."""
    assert watch(lambda: Fields(TextField(200, 200, 300, 220), TextField(0, 0, 50, 20))) == [True]
    assert watch(lambda: Fields(*[TextField(200, 200, 300, 220)] * 3)) == [None]


def test_it_tells_when_the_field_has_lost_the_keyboard(monkeypatch):
    monkeypatch.setattr("yeddin.ui.keyboard._LOOK_EVERY_S", 0.05)
    heard, made = [], []

    def build():
        made.append(Fields(TextField(), TextField(), None, TextField(), None, None, None))
        return made[0]

    watcher = Watcher(build)
    watcher.answered.connect(heard.append, type=Qt.ConnectionType.DirectConnection)
    watcher.follow(True)
    watcher.start()
    watcher.ask()
    until = time.monotonic() + 20  # a busy computer looks more slowly
    while len(heard) < 2 and time.monotonic() < until:
        time.sleep(0.02)
    watcher.follow(False)
    asked = made[0].asked
    time.sleep(0.2)
    assert watcher.end()
    assert heard[:2] == [True, False]  # one look without an answer says nothing, two do
    assert made[0].asked <= asked + 1  # and nobody is asked while there is no keyboard


def test_only_the_last_of_quick_clicks_is_looked_at():
    assert watch(lambda: Fields(TextField(), TextField()), clicks=3) == [True]


def test_no_service_no_keyboard():
    def build():
        raise OSError("there is none")

    assert watch(build) == []


# ----------------------------------------------------------------------------------------- the real thing
@pytest.fixture(scope="module")
def seen():
    if not os.environ.get("YEDDIN_DESKTOP_TESTS"):
        pytest.skip("opens windows; set YEDDIN_DESKTOP_TESTS=1 to run it")
    script = [sys.executable, str(Path(__file__).with_name("keyboard_desktop.py"))]
    if sys.platform == "linux":
        script = ["dbus-run-session", "--", "xvfb-run", "-a", "-s", "-screen 0 1600x900x24", *script]
    env = {k: v for k, v in os.environ.items() if k not in {"QT_QPA_PLATFORM", "QT_QUICK_BACKEND"}}
    env["PYTHONUTF8"] = "1"  # it prints Arabic letters
    ended = subprocess.run(script, capture_output=True, encoding="utf-8", env=env, timeout=120, check=False)  # noqa: S603
    # When the windows close, their parts complain that what they showed has gone.
    errors = "\n".join(line for line in ended.stderr.splitlines() if "of null" not in line)
    print(ended.stdout, errors[-6000:])
    assert ended.returncode == 0
    return json.loads(ended.stdout.splitlines()[-1])


def test_it_comes_for_a_text_field_only(seen):
    shown = {step: seen[step]["shown"] for step in ("button", "read only", "field", "button again")}
    # On a Mac, Qt says the same of a field that can only be read, and a button leaves the keyboard in the field.
    mac = sys.platform == "darwin"
    assert shown == {"button": False, "read only": mac, "field": True, "button again": mac}
    assert seen["clear of the field"]


def test_it_types_and_leaves_the_keyboard_where_it_is(seen):
    texts = [seen[step]["text"] for step in ("typed", "one less", "a relative", "Arabic")]
    assert texts == ["Hi 1", "Hi ", "Hi é", "Hi ضé"]
    assert all(seen[step]["keyboard"] for step in ("typed", "one less", "a relative", "Arabic", "mouse mode"))


def test_it_writes_what_is_said_after_a_yes(seen):
    assert seen["spoken"]["states"] == ["asking", "listening", "off"]
    assert seen["spoken"]["text"] == "Hi ضL'été sera beau.é"  # without the "euh", and where the cursor was
    assert seen["spoken"]["keyboard"]


def test_it_is_there_in_mouse_mode_only_and_closes(seen):
    steps = ("swipe mode", "mouse mode", "field again", "camera off")
    # It is gone when mouse mode ends, and only a click brings it back.
    assert [seen[step]["shown"] for step in steps] == [False, False, True, False]


def test_the_menu_shows_and_hides_it_whoever_clicks(seen):
    steps = ("from the menu", "no hand", "hidden from the menu", "by mouse", "closed")
    assert [seen[step]["shown"] for step in steps] == [True, True, False, True, False]


def test_it_goes_when_the_field_loses_the_keyboard(seen):
    assert not seen["the field has lost it"]["shown"]
    assert seen["from the menu, without a field"]["shown"]  # asked for, so it stays


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own search")
def test_it_types_into_the_search_of_windows(seen):
    """Its window lies in a layer above every program's: it is made lower, so that the keys can be seen and clicked."""
    if seen["search"] is None:
        pytest.skip("this Windows has no search that opens")
    assert seen["search"] == {"shown": True, "lower": True, "text": "hi", "still shown": True, "after it": False}


CHROME = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
TRIED = "YEDDIN_DESKTOP_TESTS" in os.environ and CHROME.is_file()


@pytest.mark.skipif(not TRIED, reason="opens Chrome on Windows; set YEDDIN_DESKTOP_TESTS=1 to run it")
def test_a_large_page_in_chrome_goes_on_while_yeddin_asks():
    """Asked through UI Automation, this page stood still for up to three seconds."""
    script = [sys.executable, str(Path(__file__).with_name("browser_desktop.py")), str(CHROME)]
    ended = subprocess.run(script, capture_output=True, encoding="utf-8", timeout=110, check=False)  # noqa: S603
    print(ended.stdout, ended.stderr[-3000:])
    found = json.loads(ended.stdout.splitlines()[-1])
    expected = {"field": True, "letter": True, "send": None, "button": False, "fixed": False, "words": False}
    assert found["said"] == expected
    assert found["reports"] > 10
    assert found["longest"] < 700
