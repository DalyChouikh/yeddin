"""The recorder (src/yeddin_recorder): what it asks for, what it keeps, and what it does when something goes wrong."""

import io
import json
import os
import random
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"

from PySide6.QtWidgets import QApplication

from handmaker import make_hand
from yeddin.application.engine import FrameResult
from yeddin.domain.hand import Hand, Handedness, TrackingResult
from yeddin.infrastructure.recordings import DISCARDED, NO_SEGMENT
from yeddin.ui.app import prepare
from yeddin.ui.language import words
from yeddin_recorder import MAKER, UPLOAD, guide, window
from yeddin_recorder.guide import LOWER, LYING, ORDINARY, RAISE, SEGMENTS, SITTING, Flicks, Guide, shuffled
from yeddin_recorder.keeping import Notebook, Received
from yeddin_recorder.self_test import until, watched
from yeddin_recorder.simulated import STEP_MS, Person
from yeddin_recorder.window import ABOUT, Interface, Page, Recorder, keep_in
from yeddin_recorder.words import FOLDER, learn, own
from yeddin_recorder.worker import Devices

RIGHT, LEFT = Handedness.RIGHT, Handedness.LEFT


# ------------------------------------------------------------------------------------------------ what it asks for
class Played:
    """A guide with a simulated person in front of it, without a window."""

    def __init__(self, tasks, person=None):
        self.guide = Guide(tasks, RIGHT)
        self.person = person or Person()
        self.person.asked = self.guide.view
        self.person.answer = lambda: self.guide.answer(again=False)
        self.segments = []

    def step(self):
        frame = self.person.step()
        now = frame.tracking.timestamp_ms
        self.segments.append(self.guide.update(now, frame.tracking.hands, dark=frame.needs_light))
        return self.guide.view()

    def until(self, reached, seconds=60):
        for _ in range(round(seconds * 1000 / STEP_MS)):
            if reached(view := self.step()):
                return view
        pytest.fail(f"not within {seconds} s; it shows {view}")

    def to_the_end(self, seconds=600):
        self.until(lambda _: self.guide.over, seconds)
        return self


def test_somebody_who_does_what_it_asks_is_done_in_two_minutes() -> None:
    played = Played(SITTING).to_the_end()
    assert list(played.guide.notes) == [task.segment.name for task in SITTING]
    assert all(note["finished"] for note in played.guide.notes.values())
    assert 80 < len(played.segments) * STEP_MS / 1000 < 120
    assert set(played.segments) == {NO_SEGMENT} | {SEGMENTS.index(task.segment) for task in SITTING}


def test_everybody_gets_the_flicks_in_an_order_of_their_own() -> None:
    orders = {tuple(t.segment.name for t in shuffled(SITTING, random.Random(n))) for n in range(40)}  # noqa: S311
    assert len(orders) > 15
    for order in orders:
        assert order[:4] == ("open_palm/1", "open_palm/2", "open_palm/3", "point/follow")
        assert sorted(order[4:]) == ["flick_down", "flick_left", "flick_right", "flick_up"]


def test_the_hand_goes_down_before_it_is_held_up_again() -> None:
    played = Played(SITTING[:2])
    played.until(lambda v: v.cheering)
    lower = played.until(lambda v: not v.cheering)
    assert (lower.words, lower.name, lower.value) == (LOWER, "open_palm/2", 0)
    assert played.until(lambda v: v.words != LOWER, 2).words == "Hold up an open hand"


def test_time_only_counts_while_the_hand_is_seen() -> None:
    played = Played(SITTING[:1])
    half = played.until(lambda v: v.value > 0.5).value
    played.person.hidden = True
    assert played.until(lambda v: v.warning, 3).tip == RAISE
    assert played.step().value == pytest.approx(half, abs=0.05)
    played.person.hidden = False
    assert played.until(lambda v: v.cheering, 3).tip != RAISE


def test_in_the_dark_it_asks_for_light() -> None:
    person = Person()
    person.hidden = person.dark = True
    played = Played(SITTING[:1], person)
    assert played.until(lambda v: v.warning, 3).tip == guide.LIGHT


def test_the_wrong_hand_does_not_count_and_is_told_so() -> None:
    person = Person()
    person.other_hand = True
    played = Played(SITTING[:1], person)
    view = played.until(lambda v: v.warning, 3)
    assert (view.tip, view.value) == ("Use your right hand.", 0)


def test_a_hand_that_is_not_open_does_not_wake_anything_and_is_asked_to_open() -> None:
    """Somebody who points instead would make it look as if Yeddin hadn't woken."""
    played = Played(SITTING[:1])
    hands = [make_hand(extended=frozenset({"index"})), make_hand(extended=frozenset())]
    for n in range(60):
        played.guide.update(n * STEP_MS, hands[n > 30 :][:1])
    view = played.guide.view()
    assert (view.tip, view.warning, view.value) == (guide.OPEN, True, 0)
    for n in range(60, 160):
        played.guide.update(n * STEP_MS, [make_hand()])
    assert played.guide.notes["open_palm/1"]["finished"]
    assert played.guide.notes["open_palm/1"]["not_open"] == pytest.approx(59 * STEP_MS / 1000, abs=0.05)


def test_who_holds_up_a_hand_that_is_not_seen_can_say_so_and_goes_on() -> None:
    """That Yeddin doesn't see a hand is what the recorder is there to find out."""
    person = Person()
    person.hidden = True
    played = Played(SITTING[:2], person)
    assert not played.step().stuck
    played.until(lambda v: v.stuck, 8)
    played.guide.hand_is_up()
    assert played.step().name == "open_palm/2"
    note = played.guide.notes["open_palm/1"]
    assert note["said_hand_is_up"]
    assert not note["finished"]
    assert note["seen"] == 0


def test_after_each_step_it_asks_whether_to_do_it_again_and_waits() -> None:
    dropped, tasks = [], (SITTING[0], SITTING[3], SITTING[4])
    played = Played(tasks)
    played.guide = Guide(tasks, RIGHT, dropped.append)
    played.person.asked, played.person.answer = played.guide.view, lambda: None
    asked = played.until(lambda v: v.asking)
    assert (asked.name, asked.words, asked.cheering, asked.goes_on_s) == ("open_palm/1", guide.GOOD, True, 0)
    at = len(played.segments)
    for _ in range(3000):  # a minute and a half
        played.step()
    assert played.guide.view().asking
    assert set(played.segments[at:]) == {NO_SEGMENT}

    played.guide.answer(again=True)
    assert played.step().words == LOWER  # it is about the moment when the hand comes up
    assert dropped == [0]
    played.until(lambda v: v.asking)
    assert played.guide.notes["open_palm/1"]["attempts"] == 2

    played.guide.answer(again=False)
    played.guide.answer(again=False)  # a second click isn't the answer to the next question
    assert played.step().name == "point/follow"
    played.until(lambda v: v.asking)
    assert played.step().asking
    played.guide.answer(again=False)
    played.until(lambda v: v.asking)
    assert not played.guide.over
    played.guide.answer(again=False)
    played.step()
    assert played.guide.over
    assert dropped == [0]
    assert [note["attempts"] for note in played.guide.notes.values()] == [2, 1, 1]


def test_a_step_that_ran_out_of_time_can_be_done_again_too() -> None:
    person = Person()
    person.hidden = True
    played = Played(SITTING[:1], person)
    person.answer = lambda: None
    asked = played.until(lambda v: v.asking)
    assert (asked.words, asked.cheering) == (guide.TIME_IS_UP, False)
    person.hidden = False
    played.guide.answer(again=True)
    assert played.until(lambda v: v.asking).words == guide.GOOD
    note = played.guide.notes["open_palm/1"]
    assert (note["finished"], note["attempts"]) == (True, 2)


def test_whoever_lies_out_of_reach_goes_on_without_an_answer() -> None:
    played = Played(LYING)
    played.person.answer = lambda: None
    assert played.until(lambda v: v.asking).goes_on_s == 6
    assert played.until(lambda v: not v.asking, 7).name == "open_palm/lying/2"
    assert all(note["finished"] for note in played.to_the_end().guide.notes.values())


def test_it_never_waits_for_ever() -> None:
    person = Person()
    person.hidden = True
    played = Played(SITTING, person).to_the_end()
    assert not any(note["finished"] for note in played.guide.notes.values())
    limits = sum(task.limit_s for task in SITTING)
    assert len(played.segments) * STEP_MS / 1000 < limits + 10


def test_a_hand_that_does_not_flick_is_asked_once_more_and_only_once() -> None:
    person = Person()
    person.still = True
    flick = next(task for task in SITTING if task.way == "up")
    played = Played([flick], person)
    assert played.until(lambda v: v.tip == guide.AGAIN, 20).value < 0.1
    played.to_the_end(20)
    note = played.guide.notes["flick_up"]
    assert (note["asked_again"], note["flicks"], note["finished"]) == (True, 0, True)


@pytest.mark.parametrize("way", list(guide.WAYS))
def test_it_counts_flicks_by_their_size_and_not_the_way_back(way: str) -> None:
    played = Played([next(task for task in SITTING if task.way == way)]).to_the_end(30)
    its, other = Flicks(way), Flicks({"up": "down", "down": "up", "left": "right", "right": "left"}[way])
    person = Person()
    person.asked = Guide([next(task for task in SITTING if task.way == way)], RIGHT).view
    done = 0
    for _ in range(round(13_000 / STEP_MS)):
        frame = person.step()
        for hand in frame.tracking.hands:
            its.update(frame.tracking.timestamp_ms, hand)
            other.update(frame.tracking.timestamp_ms, hand)
    done = played.guide.notes[f"flick_{way}"]["flicks"]
    assert 9 <= its.count <= 11  # one every 1.3 s
    assert 9 <= done <= 12
    assert other.count <= its.count  # the way back is as far, but it is not what was asked for


def test_a_hand_that_comes_up_into_the_picture_does_not_flick() -> None:
    comes_up = [0.95 - 0.08 * n for n in range(8)]
    counts = Flicks("up")
    for n, y in enumerate([*comes_up, *[comes_up[-1]] * 12]):
        counts.update(n * STEP_MS, make_hand(image_xy=(0.5, y)))
    assert counts.count == 0
    for n in range(20, 26):
        counts.update(n * STEP_MS, make_hand(image_xy=(0.5, comes_up[-1] - 0.08 * (n - 19))))
    assert counts.count == 1


def test_a_slow_hand_does_not_flick() -> None:
    slow = Flicks("up")
    for n in range(200):
        slow.update(n * STEP_MS, make_hand(image_xy=(0.5, 0.9 - n * 0.003)))
    assert slow.count == 0


def test_the_ten_minutes_need_no_hand_and_can_be_cut_short() -> None:
    person = Person()
    played = Played(ORDINARY, person)
    assert played.until(lambda v: v.left_s <= 590, 12).tip == ""
    assert not played.step().stuck
    played.guide.end_here()
    played.step()
    assert played.guide.over
    assert not played.guide.notes["natural/ordinary"]["finished"]
    assert len(Played(ORDINARY).to_the_end(700).segments) * STEP_MS / 1000 == pytest.approx(600, abs=2)


# ------------------------------------------------------------------------------------------------ what it keeps
def _frame(now: int, *hands: Hand, searched: bool = True, dark: bool = False) -> FrameResult:
    picture = np.full((480, 640, 3), 77, np.uint8)
    return FrameResult(picture, TrackingResult(now, hands, 5.0 if searched else 0.0), 30.0, 5.0, dark)


def test_the_file_keeps_what_yeddin_saw_and_no_picture(tmp_path: Path) -> None:
    book = Notebook(SEGMENTS, RIGHT)
    mine, other = make_hand(), make_hand(handedness=LEFT)
    touching = Hand(mine.landmarks, mine.world, RIGHT, 0.9, 640 / 480, touch=0.8)
    book.add(_frame(10, other, touching), 0)
    book.add(_frame(43, searched=False, dark=True), 0, second=mine)
    book.add(_frame(76), NO_SEGMENT)
    meta = {"created": "now", "complete": True, "screen_size": (1, 1), "settings": {"camera": {"mirror": True}}}
    path = book.save(tmp_path, "a.zip", meta, "Bonjour, voilà\r\n")

    assert [file.name for file in tmp_path.iterdir()] == ["a.zip"]
    with zipfile.ZipFile(path) as made:
        assert sorted(made.namelist()) == ["about.txt", "more.npz", "recording.npz"]
        for name in ("more.npz", "recording.npz"):
            with np.load(io.BytesIO(made.read(name))) as z:
                assert all(z[key].size < 480 * 640 for key in z.files)  # no picture, not even a small one

    got = Received.load(path)
    assert got.about == "Bonjour, voilà\r\n"
    assert got.recording.meta["frame_size"] == [640, 480]
    assert got.recording.t_ms.tolist() == [10, 43, 76]
    assert got.searched.tolist() == [True, False, True]
    assert got.dark.tolist() == [False, True, False]
    first, *none = got.hands()
    assert first is not None
    assert first.handedness is RIGHT
    assert first.touch == pytest.approx(0.8)
    assert none == [None, None]
    assert list(got.looks) == [1]
    assert np.allclose(got.looks[1].landmarks, mine.landmarks)


def test_the_file_is_whole_or_as_it_was(tmp_path: Path) -> None:
    book = Notebook(SEGMENTS, RIGHT)
    book.add(_frame(10, make_hand()), 0)
    path = book.save(tmp_path, "a.zip", {"settings": {}}, "one")
    with pytest.raises(UnicodeEncodeError):
        book.save(tmp_path, "a.zip", {"settings": {}}, "\ud800")
    assert Received.load(path).about == "one"
    assert [file.name for file in tmp_path.iterdir()] == ["a.zip"]


def test_a_folder_that_refuses_is_passed_over(tmp_path: Path) -> None:
    """Windows can keep new programs off the desktop."""
    asked = []

    def save(folder: Path) -> Path:
        asked.append(folder.name)
        if folder.name == "Desktop":
            raise PermissionError(13, "Access is denied")
        return folder / "a.zip"

    places = [tmp_path / "Desktop", tmp_path / "Downloads", tmp_path / "home"]
    assert keep_in(places, save).parent.name == "Downloads"
    assert asked == ["Desktop", "Downloads"]
    with pytest.raises(OSError, match="no folder"):
        keep_in(places[:1], save)


# ------------------------------------------------------------------------------------------------ the whole program
@pytest.fixture(scope="module")
def app():
    prepare()
    learn()
    return QApplication.instance() or QApplication(sys.argv[:1])


class Used:
    """The program in use: its window, and the person before the camera."""

    def __init__(self, folder: Path, language: str = "en", log_text=lambda: "", **more) -> None:
        self.folder, self.person, self.closed = folder, Person(), False
        self.recorder = Recorder(language, Devices(self.person), places=lambda: [folder], log_text=log_text, **more)
        self.person.asked = watched(self.recorder)
        self.person.answer = lambda: self.recorder.answer(again=False)
        self.interface = Interface(self.recorder)

    def to_the_camera(self) -> None:
        self.recorder.agree()
        self.recorder.setHand("Right")
        self.recorder.setBefore("Yes")
        self.recorder.answered()
        until(lambda: self.recorder.image is not None, "a picture", 10)

    def page(self, page: Page, seconds: float = 30) -> None:
        until(lambda: self.recorder.at is page, page, seconds)

    def files(self) -> list[str]:
        return sorted(file.name for file in self.folder.iterdir())


@pytest.fixture
def use(app, tmp_path):
    used = []

    def use(*args, **more):
        used.append(Used(tmp_path, *args, **more))
        return used[-1]

    yield use
    for one in used:
        assert one.closed or one.interface.close()


def test_a_session_leaves_one_file_with_everything_that_was_asked(use, caplog) -> None:
    used = use()
    recorder = used.recorder
    assert used.person.opened == 0  # no camera before the user agrees
    used.to_the_camera()
    recorder.begin()
    used.page(Page.MORE)
    assert (used.person.opened, used.person.closed) == (1, 1)  # and it is off between the parts
    [name] = used.files()
    assert re.fullmatch(r"Yeddin recording \d{4}-\d\d-\d\d \d\d\.\d\d\.zip", name)
    before = Received.load(used.folder / name)

    recorder.leaveRunning()
    used.page(Page.ORDINARY)
    used.page(Page.MORE)
    recorder.lieDown()
    until(lambda: recorder.image is not None, "a picture", 10)
    recorder.begin()
    used.page(Page.GUIDE)
    used.page(Page.MORE)
    assert used.files() == [name]

    after = Received.load(used.folder / name)
    assert len(before.recording.t_ms) < len(after.recording.t_ms)
    assert (np.diff(after.recording.t_ms) > 0).all()
    said = after.recording.meta["recorder"]
    assert said["answers"] == {"hand": "Right", "used Yeddin before": "Yes"}
    assert set(said["tasks"]) == {task.segment.name for task in (*SITTING, *ORDINARY, *LYING)}
    assert all(note["finished"] for note in said["tasks"].values())
    assert MAKER in after.about
    assert "Simulated camera" in after.about
    assert after.recording.dominant_hand is RIGHT
    assert not [record.message for record in caplog.records if record.levelname != "INFO"]


def test_a_step_done_again_takes_the_place_of_the_first_attempt(use) -> None:
    used, asked = use(), []

    def answer() -> None:
        view = used.recorder.worker.part.guide.view()
        asked.append(view.name)
        used.recorder.answer(asked == ["open_palm/1"] or (asked.count("flick_up") == 1 and view.name == "flick_up"))

    used.person.answer = answer
    used.to_the_camera()
    used.recorder.begin()
    used.page(Page.MORE)
    [name] = used.files()
    recording = Received.load(used.folder / name).recording
    notes = recording.meta["recorder"]["tasks"]
    assert {step for step, note in notes.items() if note["attempts"] == 2} == {"open_palm/1", "flick_up"}
    assert 13 < recording.mask("flick_up").sum() * STEP_MS / 1000 < 16  # one attempt
    assert (recording.segment == DISCARDED).sum() * STEP_MS / 1000 > 16  # the others are there, and count for nothing


def test_the_fingertip_is_known_to_the_dot(use) -> None:
    recorder = use().recorder
    recorder.setHand("Right")
    assert recorder.fingertip.x() < 0
    left, right = make_hand(image_xy=(0.2, 0.5), handedness=LEFT), make_hand(image_xy=(0.7, 0.5))
    recorder.hands = (left, right)
    assert recorder.fingertip.x() == pytest.approx(float(right.landmarks[8, 0]))
    assert recorder.fingertip.y() == pytest.approx(float(right.landmarks[8, 1]))


def test_the_address_is_the_one_for_those_who_fill_in_the_form() -> None:
    assert re.fullmatch(r"https://docs\.google\.com/forms/d/e/[\w-]+/viewform", UPLOAD)


def test_the_upload_only_opens_a_page(use, monkeypatch) -> None:
    opened = []
    monkeypatch.setattr(window.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    assert not use(upload_to="").recorder.canUpload
    recorder = use(upload_to="https://example.org/form").recorder
    assert recorder.canUpload
    recorder.upload()
    assert opened == ["https://example.org/form"]


def test_who_closes_the_window_before_the_end_leaves_nothing(use) -> None:
    used = use()
    used.to_the_camera()
    used.person.stops_when = lambda view: view.name.startswith("flick")
    used.recorder.begin()
    until(used.person.stopped.is_set, "the flicks")
    used.closed = used.interface.close()
    assert used.closed
    assert used.files() == []
    assert used.person.closed == 1


def test_a_camera_that_goes_away_costs_only_the_part_it_was_in(use) -> None:
    used = use()
    used.to_the_camera()
    used.person.stops_when = lambda view: view.name == "point/follow" and view.value > 0.5
    used.recorder.begin()
    until(used.person.stopped.is_set, "the dot")
    used.person.unplugged = True
    used.page(Page.ERROR)
    assert used.recorder.message == "The camera stopped sending pictures."
    assert used.files() == []
    until(lambda: used.recorder.worker is None, "the end of the thread")

    used.person.unplugged = False
    used.person.go_on()
    used.recorder.tryAgain()
    until(lambda: used.recorder.image is not None, "a picture", 10)
    used.recorder.begin()
    used.page(Page.MORE)
    [name] = used.files()
    recording = Received.load(used.folder / name).recording
    follow = recording.mask("point/follow")
    assert 14 < follow.sum() * STEP_MS / 1000 < 20  # the second attempt alone


def test_the_next_part_waits_for_its_own_camera(use) -> None:
    used = use()
    used.to_the_camera()
    used.recorder.otherCamera()
    used.recorder.begin()  # at once: the first camera is still closing
    assert used.recorder.at is Page.CAMERA
    until(lambda: used.person.opened == 2 and used.recorder.image is not None, "the other camera", 10)
    used.recorder.begin()
    assert used.recorder.at is Page.GUIDE


def test_another_camera_opens_after_the_first_has_closed(use) -> None:
    used = use()
    used.to_the_camera()
    used.recorder.otherCamera()
    until(lambda: used.person.opened == 2 and used.recorder.image is not None, "the other camera", 10)
    assert used.person.closed == 1
    assert used.recorder._settings().camera.index == 1


def test_a_mistake_of_ours_is_written_down_for_the_maker(use, monkeypatch) -> None:
    used = use("fr", log_text=lambda: f"Traceback: {Path.home()}/there")
    used.to_the_camera()
    monkeypatch.setattr(used.person, "step", lambda: 1 / 0)
    used.page(Page.ERROR)
    assert used.files() == ["Yeddin recorder problem.txt"]
    assert (used.folder / "Yeddin recorder problem.txt").read_text() == "Traceback: ~/there"
    assert "Yeddin recorder problem.txt" in used.recorder.message
    assert MAKER in used.recorder.message


def test_it_never_reaches_for_the_mouse_or_the_network(use, monkeypatch) -> None:
    import socket

    from yeddin import bootstrap

    def refuse(*_):
        raise AssertionError("the recorder has no business here")

    for name in ("build_pointer", "build_keys", "build_controller", "build_session"):
        monkeypatch.setattr(bootstrap, name, refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr("PySide6.QtNetwork.QNetworkAccessManager.get", refuse)
    used = use()
    used.to_the_camera()
    used.recorder.begin()
    used.page(Page.MORE)
    source = "".join(file.read_text(encoding="utf-8") for file in Path(window.__file__).parent.rglob("*.py"))
    assert not re.search(r"QtNetwork|requests|urllib|socket|build_pointer|build_keys|VideoWriter|imwrite", source)


# ------------------------------------------------------------------------------------------------ its words
def _said() -> set[str]:
    qml = (Path(window.__file__).parent / "qml" / "Main.qml").read_text(encoding="utf-8")
    texts = set()
    for call in re.findall(r"Words\.say\((.*)", qml):  # up to the end of the line: a call may choose between texts
        texts |= {text for text in re.findall(r'"([^"]*)"', call) if re.search(r"[a-z]{2}", text)}
    texts -= {"Right", "Left"}
    tasks = (*SITTING, *LYING, *ORDINARY)
    texts |= {t.segment.instruction for t in tasks} | {t.tip for t in tasks if t.tip}
    return texts | {
        RAISE,
        guide.LIGHT,
        guide.AGAIN,
        guide.GOOD,
        guide.NOT_GOOD,
        guide.TIME_IS_UP,
        guide.STILL_WANTED,
        guide.OPEN,
        LOWER,
        *guide.OTHER.values(),
        *ABOUT,
        "Yes",
        "No",
        "Left",
        "Right",
    }


@pytest.mark.parametrize("language", ["fr", "ar"])
def test_everything_it_says_is_there_in_every_language(language: str) -> None:
    table = json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))
    learn()
    missing = {text for text in _said() if text not in words(language)}
    names = {"file", "clock", "sofa", "natural/ordinary", "send", "points", "leave"}
    assert missing - names == set()
    for english, said in table.items():
        assert sorted(re.findall(r"%\d", english)) == sorted(re.findall(r"%\d", said)), english
    assert own(language) == table
