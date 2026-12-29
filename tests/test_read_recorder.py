"""tools/read_recorder.py: what it says about files whose content is known."""

import sys
from pathlib import Path

import pytest
import read_recorder
from read_recorder import _answers, likely, read, summary, table

from yeddin.domain.hand import Handedness
from yeddin_recorder.guide import ORDINARY, SEGMENTS, SITTING, Guide
from yeddin_recorder.keeping import Notebook
from yeddin_recorder.simulated import STEP_MS, Person


def _file(
    path: Path,
    *,
    knew: str = "No",
    palm_at_s: tuple[float, ...] = (),
    minutes: float = 1.0,
    absent: tuple[str, ...] = (),
) -> Path:
    """Somebody who does what is asked, and then holds up an open hand for a moment at these times."""
    person, book, notes = Person(), Notebook(SEGMENTS, Handedness.RIGHT), {}
    guide = Guide(SITTING, Handedness.RIGHT)
    person.asked, person.answer = guide.view, lambda: guide.answer(again=False)
    while not guide.over:
        person.hidden = guide.view().name in absent
        frame = person.step()
        book.add(frame, guide.update(frame.tracking.timestamp_ms, frame.tracking.hands))
    notes |= guide.notes
    guide, began = Guide(ORDINARY, Handedness.RIGHT), None
    palm = Guide(SITTING[:1], Handedness.RIGHT)
    palm.update(0, ())
    for _ in range(round(minutes * 60_000 / STEP_MS)):
        now = person._now
        began = now if began is None else began
        up = any(at <= (now - began) / 1000 < at + 2 for at in palm_at_s)
        person.asked = palm.view if up else guide.view
        frame = person.step()
        book.add(frame, guide.update(frame.tracking.timestamp_ms, frame.tracking.hands))
    meta = {
        "settings": {"camera": {"mirror": True}, "control": {"dominant_hand": "Right"}},
        "recorder": {"answers": {"hand": "Right", "used Yeddin before": knew}, "tasks": notes},
    }
    return book.save(path.parent, path.name, meta, "")


def test_somebody_who_does_everything_as_asked(tmp_path: Path) -> None:
    person = read(_file(tmp_path / "a.zip", palm_at_s=(10, 20), minutes=0.5))
    assert [w is not None and w < 2.5 for w in person["wakes"].values()] == [True] * 3
    for name, flicks in person["flicks"].items():
        assert flicks["made"] >= 9, name
        assert flicks["understood"] >= flicks["made"] - 1, name
        assert (flicks["opposite"], flicks["other"], flicks["nobody"]) == (0, 0, []), name
    assert person["pointing"] == {"mouse": [], "swipe": []}
    assert person["ordinary"]["woke"] == 2  # both open hands, and nothing else
    assert person["ordinary"]["minutes"] == pytest.approx(0.5, abs=0.02)

    [_, line] = table([person])
    assert "3/3" in line
    told = "\n".join(summary([person]))
    assert "woke it the first time:       1 of 1 people" in told
    assert "ordinary time:                woke 2 times" in told


def test_a_step_that_nobody_did_does_not_count_against_yeddin(tmp_path: Path) -> None:
    person = read(_file(tmp_path / "a.zip", minutes=0.05, absent=("open_palm/2",)))
    assert list(person["wakes"]) == ["open_palm/1", "open_palm/3"]
    assert person["left_out"] == ["open_palm/2"]
    assert "left out: 1 times to wake it that nobody did" in "\n".join(summary([person]))


def test_a_flick_gets_one_answer_at_most() -> None:
    made = [1000, 2000, 3000, 4000]
    actions = [(1100, "swipe_up"), (1200, "swipe_up"), (2100, "swipe_down"), (3100, "play_pause"), (6000, "swipe_up")]
    got = _answers(made, actions, "up", end=7000)
    assert (got["made"], got["understood"], got["opposite"], got["other"]) == (4, 1, 1, 1)
    assert got["first"] is True
    assert got["nobody"] == ["swipe_up", "swipe_up"]  # the second answer to the first flick, and one out of nothing
    assert _answers([], [], "up", 1)["first"] is None


def test_an_answer_may_come_late_but_not_with_the_next_flick() -> None:
    late = _answers([1000, 3000], [(1960, "swipe_down"), (3100, "swipe_down")], "down", 5000)
    assert (late["understood"], late["nobody"]) == (2, [])
    quick = _answers([1000, 1900], [(1800, "swipe_down")], "down", 5000)
    assert (quick["understood"], quick["first"]) == (1, False)
    assert _answers([], [(1800, "swipe_down")], "down", 5000)["nobody"] == ["swipe_down"]


def test_few_people_say_little() -> None:
    assert likely(8, 8) == (pytest.approx(0.631, abs=0.001), 1.0)
    assert likely(0, 10) == (0.0, pytest.approx(0.308, abs=0.001))
    assert likely(5, 10) == (pytest.approx(0.187, abs=0.001), pytest.approx(0.813, abs=0.001))


def test_who_knows_yeddin_counts_apart(tmp_path: Path, capsys, monkeypatch) -> None:
    """Every file goes through a process of its own, with the Yeddin that was asked for."""
    for name, knew in (("new.zip", "No"), ("friend.zip", "Yes")):
        _file(tmp_path / name, knew=knew, minutes=0.1)
    monkeypatch.setattr(sys, "argv", ["read_recorder.py", str(tmp_path)])
    assert read_recorder.main() == 0
    new, knows = capsys.readouterr().out.split("Had used Yeddin before: 1")
    assert "New to Yeddin: 1" in new
    assert ("new.zip" in new, "friend.zip" in new) == (True, False)
    assert ("new.zip" in knows, "friend.zip" in knows) == (False, True)
