"""The interface in every language: nothing is forgotten, nothing is cut off, and Arabic runs from right to left."""

import ast
import json
import logging
import re
import threading
from itertools import product
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem

from test_interface import FakeWorkers, app, items, packet, wait  # noqa: F401 (app is a fixture)
from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.practice import STEPS
from yeddin.core.settings import InterfaceSettings, Settings
from yeddin.domain.gestures import Pose
from yeddin.domain.ports import MouseButton
from yeddin.ui import language
from yeddin.ui.app import Interface
from yeddin.ui.backend import Phase
from yeddin.ui.gesture_guide import hints
from yeddin.ui.language import LANGUAGES, Translator, language_for, say, words
from yeddin.ui.packs import Packs

SOURCE = Path(language.__file__).parents[1]
OTHERS = [code for code in LANGUAGES if code != "en"]
MOUSE, SWIPE, SLEEPING = ControlState.MOUSE, ControlState.SWIPE, ControlState.SLEEPING
NARROW = "\u00a0"


def places(text):
    return sorted(re.findall(r"%\d", text))


# --- which one ---


@pytest.mark.parametrize(
    ("chosen", "wanted", "expected"),
    [
        ("", ["fr-TN", "ar-TN", "en-US"], "fr"),
        ("", ["de-DE", "ar_TN"], "ar"),
        ("", ["de", "it-IT"], "en"),
        ("", [], "en"),
        ("en", ["fr-FR"], "en"),
        ("tlh", ["fr"], "fr"),  # a settings file from somewhere else
    ],
)
def test_the_language_is_the_chosen_one_else_the_systems(chosen, wanted, expected):
    assert language_for(chosen, wanted) == expected


# --- the words ---


def test_the_languages_have_the_same_texts_with_the_same_values():
    first, *others = (words(code) for code in OTHERS)
    assert all(other.keys() == first.keys() for other in others)
    for code, english in product(OTHERS, first):
        said = words(code)[english]
        assert said.strip() == said != "", english
        assert places(said) == places(english), (code, english)


def test_no_text_is_left_in_english():
    same = {code: {english for english, said in words(code).items() if said == english} for code in OTHERS}
    assert same["fr"] <= {"Auto", "Zoom", "Volume", "Mode", "Services"}
    assert same["ar"] == set()
    assert {said for said in words("ar").values() if not re.search("[\u0600-\u06ff]", said)} == {"%1%"}


def test_french_keeps_its_signs_on_the_line_of_the_word_before():
    for said in words("fr").values():
        assert not re.search(r" ([:;?!»]|%(?!\d))|« |[^\s\u00a0][;?!»]", said), said
        assert "'" not in said, f"not the French sign: {said}"


def test_every_json_is_as_the_code_reads_it():
    for code in OTHERS:
        pairs = json.loads(
            (SOURCE / "ui" / "assets" / "words" / f"{code}.json").read_text(encoding="utf-8"),
            object_pairs_hook=lambda found: found,
        )
        assert len(pairs) == len(words(code)), "a text that is there twice"


# --- say ---


def test_a_text_gets_its_values_in_their_places():
    assert say("en", "Get %1", "1.9.0") == "Get 1.9.0"
    assert say("fr", "%1 %", 35) == f"35{NARROW}%"
    assert say("fr", "Get %1", "%2").endswith("%2"), "a value isn't a place"


def test_a_finished_sentence_is_found_by_its_shape():
    assert say("fr", "Downloading the hand model, 35%") == f"Téléchargement du modèle de la main, 35{NARROW}%"
    assert "caméra 2" in say(
        "fr",
        "Camera 2 could not be opened. Check that it is connected, allowed for your user, and not used by another app.",
    ).replace(NARROW, " ")


def test_a_text_without_words_stays_and_is_noticed_once(caplog):
    language._missing.cache_clear()
    for _ in range(3):
        assert say("fr", "Nobody has thought of this") == "Nobody has thought of this"
    assert len(caplog.records) == 1
    assert say("fr", "") == ""
    assert len(caplog.records) == 1


def test_an_arabic_sentence_runs_from_the_right_whatever_it_begins_with():
    assert say("ar", "Yeddin: the camera is on").startswith("\u200fYeddin")
    assert not say("ar", "Start").startswith("\u200f")


# --- every text there is ---

CAMERA = "Camera %%1 could not be opened. Check that it is connected, %s, and not used by another app."
NOT_SHOWN = {
    "ui/app.py": {"Yeddin", "Translator", "Yeddin Text", "Yeddin Arabic", "%1 did not load; the log has the reason"},
    "ui/items.py": {"Yeddin"},
    "ui/language.py": {"Yeddin", "English"},
    "ui/packs.py": {"English", "French"},  # they come together
    "infrastructure/camera.py": {"Camera %1", "Camera is not open", "Camera %1 · %1×%1 · %1 fps · %1", CAMERA % "%1"},
    "application/practice.py": {"This is your %1 hand."},  # left or right
}
WITH_TEXTS = (
    "ui/*.py", "infrastructure/camera.py", "application/practice.py",
    "application/gesture_control.py", "application/engine.py", "application/voice_typing.py",
)  # fmt: skip
LOGGED_ONLY = {"self_test.py", "hotkey.py"}


def in_python(tree):
    """What reads like a text: a capital, and small letters or several words. Not the docstrings and the log."""
    passed = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            passed.add(node.value)
        elif isinstance(node, ast.Call) and getattr(getattr(node.func, "value", None), "id", "") == "log":
            passed |= set(ast.walk(node))
        elif isinstance(node, ast.JoinedStr):
            passed |= set(ast.walk(node)) - {node}
    for node in ast.walk(tree):
        if node in passed:
            continue
        text = ""
        if isinstance(node, ast.JoinedStr):
            text = "".join(part.value if isinstance(part, ast.Constant) else "%1" for part in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        if re.fullmatch(r"[A-Z][a-z]+|([A-Z]|macOS|%1).*\s.*[a-z]{2}.*", text, re.DOTALL):
            yield text


def in_qml(source):
    for start in re.finditer(r"Words\.say\(", source):
        depth, end = 1, start.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(source[end], 0)
            end += 1
        said = re.sub(r'[=!]== "[^"]*"', "", source[start.end() : end - 1])
        yield from (text for text in re.findall(r'"((?:[^"\\]|\\.)+)"', said) if re.search(r"[A-Z%]", text))
    yield from re.findall(r'\bwords: "([^"]+)"', source)


@pytest.fixture(scope="module")
def texts():
    found = {
        path.relative_to(SOURCE).as_posix(): set(in_python(ast.parse(path.read_text(encoding="utf-8"))))
        for pattern in WITH_TEXTS
        for path in SOURCE.glob(pattern)
        if path.name not in LOGGED_ONLY
    }
    found |= {path.name: set(in_qml(path.read_text(encoding="utf-8"))) for path in (SOURCE / "ui/qml").glob("*.qml")}
    found["the hints"] = {
        text
        for state, natural, slides in product((MOUSE, SWIPE, SLEEPING), (True, False), (True, False))
        for hint in hints(state, natural=natural, slides=slides)
        for text in (hint["gesture"], hint["action"])
    }
    for file in ("infrastructure/mac.py", "infrastructure/uinput.py"):  # among names of the system, the sentences
        tree = ast.parse((SOURCE / file).read_text(encoding="utf-8"))
        found[file] = {text for text in in_python(tree) if text.endswith(".")}
    found["the voices"] = {pack.name for pack in Packs().packs}
    return {file: {text for text in these if text not in NOT_SHOWN.get(file, ())} for file, these in found.items()}


def test_every_text_has_its_words(texts, caplog):
    language._missing.cache_clear()
    for these in texts.values():
        for text in these:
            say("fr", text)
    assert [record.message for record in caplog.records] == []
    assert len(set().union(*texts.values())) > 150, "the search still finds them"


def test_no_words_are_there_for_nothing(texts):
    """A text that changed in the code leaves its old words behind."""
    used = set().union(*texts.values())
    left = {english for english in words("fr") if english not in used}
    composed = {f"This is your {hand} hand." for hand in ("left", "right")} | {"English and French", "Left", "Right"}
    assert {text for text in left - composed if not text.startswith("Camera %1 could not be opened")} == set()


# --- on the screen ---


def settings_in(code):
    return Settings(interface=InterfaceSettings(language=code, practised=True))


@pytest.fixture
def interface_in(app, caplog):  # noqa: F811
    made = []

    def make(code):
        made.append(Interface(settings_in(code), lambda _: None))
        return made[-1]

    language._missing.cache_clear()
    with caplog.at_level(logging.WARNING):
        yield make
        for interface in made:
            interface.close()
    assert [r.message for r in caplog.records if "QML" in r.message or "No words" in r.message] == []


def shown(item):
    while item is not None:
        if not item.isVisible() or item.opacity() < 0.05:
            return False
        item = item.parentItem()
    return True


def labels(window):
    return [item for item in items(window.contentItem()) if item.property("truncated") is not None and shown(item)]


def every_state(interface, monkeypatch):
    """Each with the window to look at."""
    window, island, b = interface.window, interface.island, interface.backend
    keyboard = interface.keyboard.window
    FakeWorkers(b, monkeypatch)
    interface.open()
    wait(100)
    yield "the start", window
    window.setProperty("sheet", "settings")
    wait(800)
    for waiting in (None, False, True):  # none, a download, and one without internet
        for pack in interface.packs.packs if waiting is not None else ():
            pack._wanted, pack.share, pack._waiting = threading.Event(), 0.99, waiting
            pack.changed.emit()
        wait(60)
        yield "settings", window
        for row in [item for item in items(window.contentItem()) if item.property("tip")]:
            window.findChild(QQuickItem, "tooltip").setProperty("text", row.property("tip"))
            yield "tooltip", window
    window.setProperty("sheet", "guide")
    b.start()
    b.show(packet(ControlStatus(MOUSE, Pose.POINT)))
    wait(900)
    for (state, action), natural, slides in product(
        ((MOUSE, "Double click"), (SWIPE, "Previous track")), (True, False), (True, False)
    ):
        b.setOption("natural", natural)
        b.setOption("swipesFor", "slides" if slides else "videos")
        b.show(packet(ControlStatus(state, Pose.POINT, action=action, button=MouseButton.LEFT)))
        wait(150)
        yield "guide", window
        assert len(labels(island)) > 14, "its list is open"
        yield "over the desktop", island
    window.setProperty("sheet", "")
    wait(900)
    b.practise()
    for _ in STEPS:
        b.show(packet(ControlStatus(SLEEPING)))
        wait(60)
        yield "practice", window
        b._practice.skip()
    b._practice = b._thread = b._worker = None
    for text in (text for text in words("fr") if text.endswith((".", "ready")) and len(text) > 60):
        b._set_phase(Phase.ERROR, text.replace("%1", "2"))
        wait(60)
        yield text, window
    keyboard.setProperty("wanted", True)
    wait(300)
    yield "keyboard", keyboard
    for pack in interface.packs.packs:
        pack._ended()
        pack.changed.emit()
    wait(60)
    yield "keyboard", keyboard


@pytest.mark.parametrize("code", LANGUAGES)
def test_everything_shown_is_in_the_language_and_whole(interface_in, monkeypatch, code):
    interface = interface_in(code)
    texts = words("fr") if code == "en" else words(code).values()
    ways = [re.compile(re.sub(r"%\d", "(.+)", re.escape(said))) for said in texts]
    free = re.compile(r"[\W\d_]*|.|Yeddin.*|" + "|".join([*LANGUAGES.values(), "space", "abc"]))
    for state, window in every_state(interface, monkeypatch):
        for label in labels(window):
            text = label.property("text").lstrip("\u200f")
            assert not label.property("truncated"), (state, text)
            assert free.fullmatch(text) or any(way.fullmatch(text) for way in ways), (state, text)


def places_of(window):
    """Where each text and each control is, from the left and from the right."""
    found = []
    for item in items(window.contentItem()):
        if item.property("size") is not None and item.property("text") and shown(item):
            left = item.mapToItem(window.contentItem(), 0, 0).x()
            found.append((item.property("text"), left, item.width()))
    return found


def at_rest(window):
    """The places, once nothing moves any more."""
    before = None
    for _ in range(40):
        wait(80)
        now = places_of(window)
        if now == before:
            return now
        before = now
    raise AssertionError("it never comes to rest")


def test_arabic_is_the_mirror_of_the_others(interface_in, monkeypatch):
    """With the same words, so that every place can be compared."""
    seen = {}
    for way in ("left to right", "right to left"):
        monkeypatch.setattr(language, "RIGHT_TO_LEFT", {"en"} if way == "right to left" else set())
        interface = interface_in("en")
        window, b = interface.window, interface.backend
        FakeWorkers(b, monkeypatch)
        interface.open()
        found = seen[way] = {}
        window.setProperty("sheet", "settings")
        found["settings"] = at_rest(window)
        window.setProperty("sheet", "guide")
        b.start()
        b.show(packet(ControlStatus(MOUSE, Pose.POINT, button=MouseButton.LEFT)))
        found["guide"] = at_rest(window)
        window.setProperty("sheet", "")
        b.practise()
        found["practice"] = at_rest(window)
        width = window.width()
    kept = {"Left", "Right", "Yeddin"}  # the real left and right, and the window's frame
    for state, straight in seen["left to right"].items():
        mirrored = seen["right to left"][state]
        assert [text for text, *_ in mirrored] == [text for text, *_ in straight]
        assert len(straight) > {"settings": 20, "guide": 20, "practice": 3}[state]
        for (text, left, wide), (_, its_left, its_wide) in zip(straight, mirrored, strict=True):
            if text not in kept:
                assert (state, text, its_left + its_wide) == (state, text, pytest.approx(width - left, abs=1.5))
                assert its_wide == pytest.approx(wide, abs=1.5)


def test_the_language_changes_at_once_everywhere(interface_in):
    interface = interface_in("en")
    window, b, tray = interface.window, interface.backend, interface.tray
    interface.open()
    window.setProperty("sheet", "settings")
    wait(900)
    row = next(item for item in items(window.contentItem()) if item.property("tip"))
    assert (row.property("name"), tray.first.text()) == ("Language", "Open Yeddin")
    b.setOption("language", "fr")
    assert (row.property("name"), tray.first.text()) == ("Langue", "Ouvrir Yeddin")
    b.setOption("language", "ar")
    assert row.property("name") == "اللغة"
    assert tray.first.text().strip("\u202b\u202c") == "فتح Yeddin"
    assert tray.menu.layoutDirection() == Qt.LayoutDirection.RightToLeft


def test_only_the_open_menu_turns_the_direction_of_the_program(interface_in):
    """The window's buttons are on the right in every language, where the system looks for them."""
    menu = interface_in("ar").tray.menu
    assert QGuiApplication.layoutDirection() == Qt.LayoutDirection.LeftToRight
    menu.popup(QPoint(10, 10))
    assert QGuiApplication.layoutDirection() == Qt.LayoutDirection.RightToLeft
    menu.close()
    assert QGuiApplication.layoutDirection() == Qt.LayoutDirection.LeftToRight


def test_the_choice_is_kept_as_a_code(app):  # noqa: F811
    saved = []
    interface = Interface(settings_in(""), saved.append)
    interface.backend.setOption("language", "ar")
    assert saved[-1].interface.language == interface.backend.language == "ar"
    interface.close()


def test_whole_numbers_from_the_window_have_no_point():
    assert Translator().translate("fr", "%1 %", [35.0]) == f"35{NARROW}%"
