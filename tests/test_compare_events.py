"""tools/compare_events.py notices what a count of right and wrong swipes hides."""

from __future__ import annotations

from pathlib import Path

import pytest
from compare_events import Action, Desk, Difference, compare, pairs, play, verdict
from evaluate_models import TestRecording as Listed

from test_build_dataset import _record
from yeddin.core.settings import Settings
from yeddin.domain.ports import MouseButton, SystemKey

TEST = Listed("r.npz", frozenset({"motion"}))


def _steps(tmp_path: Path) -> tuple[Difference, int, int]:
    """Nothing, and when the recording's steps "swipe right" and "keep still" begin."""
    rec = _record(tmp_path / "r.npz")  # segments: 0 fist/move, 1 swipe_right/idle1, 2 swipe_right/1
    idle, asked = (int(rec.t_ms[rec.segment == i][0]) for i in (1, 2))
    return Difference(), asked, idle


def _compare(tmp_path: Path, before: list[Action], now: list[Action], mode: str = "swipe") -> Difference:
    return compare(_record(tmp_path / "r.npz"), TEST, mode, before, now)


def test_the_same_actions_are_the_same(tmp_path: Path) -> None:
    _, asked, idle = _steps(tmp_path)
    actions = [(idle + 100, "swipe_up"), (asked + 500, "swipe_right")]
    found = _compare(tmp_path, actions, [(t + 33, what) for t, what in actions])
    assert (found.same, found.better, found.worse) == (2, [], [])


@pytest.mark.parametrize(
    ("now", "why"),
    [
        ([], "gone: swipe_right"),
        ([(500, "swipe_right"), (540, "swipe_right")], "new: swipe_right"),  # sent twice
        ([(500, "swipe_right"), (900, "swipe_left")], "new: swipe_left"),
        ([(500, "swipe_right"), (200, "play_pause")], "new: play_pause"),
        ([(600, "swipe_right")], "100 ms later: swipe_right"),
        ([(900, "swipe_right")], "400 ms later: swipe_right"),
    ],
)
def test_every_loss_is_named(tmp_path: Path, now: list[Action], why: str) -> None:
    _, asked, _ = _steps(tmp_path)
    found = _compare(tmp_path, [(asked + 500, "swipe_right")], sorted((asked + t, what) for t, what in now))
    assert len(found.worse) == 1
    assert found.worse[0].startswith(why)
    assert found.better == []


def test_a_gain_is_named_too(tmp_path: Path) -> None:
    _, asked, idle = _steps(tmp_path)
    found = _compare(tmp_path, [(idle + 100, "swipe_up")], [(asked + 500, "swipe_right")])
    assert [line.split(" at ")[0] for line in found.better] == ["gone: swipe_up", "new: swipe_right"]
    assert found.worse == []


def test_what_the_recording_cannot_judge_stands_in_the_way(tmp_path: Path) -> None:
    _, asked, _ = _steps(tmp_path)
    assert _compare(tmp_path, [], [(asked + 500, "press left")], mode="mouse").worse
    assert _compare(tmp_path, [(asked + 500, "press left")], [], mode="mouse").worse


def test_pairs_as_many_as_possible_one_to_one() -> None:
    before, now = [(0, "a"), (400, "a"), (2000, "a")], [(390, "a"), (800, "a"), (2000, "b")]
    assert set(pairs(before, now)) == {
        ((0, "a"), (390, "a")),
        ((400, "a"), (800, "a")),
        ((2000, "a"), None),
        (None, (2000, "b")),
    }


def test_a_tie_a_trade_and_one_lucky_recording_do_not_pass() -> None:
    gain, loss, tie = Difference(better=["x"]), Difference(worse=["y"]), Difference(same=5)
    assert verdict({"swipe a": tie, "swipe b": tie}) == ["better in 0 recordings, 2 are needed"]
    assert verdict({"swipe a": gain, "mouse a": gain}) == ["better in 1 recordings, 2 are needed"]
    assert verdict({"swipe a": gain, "swipe b": gain, "mouse c": loss}) == ["mouse c: y"]
    assert verdict({"swipe a": gain, "swipe b": gain, "swipe c": tie}) == []


def test_the_desk_notes_everything_and_a_scrolled_page_once(tmp_path: Path) -> None:
    desk = Desk(notches=3)
    desk.tap(SystemKey.NEXT_TRACK)
    desk.press(MouseButton.LEFT)
    desk.release(MouseButton.LEFT)
    for desk.t_ms in range(0, 300, 33):
        desk.scroll(40)
    desk.scroll(-360)
    desk.zoom(120)
    assert [what for _, what in desk.actions] == [
        "swipe_right",
        "press left",
        "release left",
        "scroll down",
        "swipe_up",
        "zoom in",
    ]


@pytest.mark.parametrize("mode", ["swipe", "mouse", "asleep"])
def test_a_recording_plays_the_same_twice(tmp_path: Path, mode: str) -> None:
    _record(tmp_path / "r.npz")
    assert Settings().control.swipe_notches * 120 == 360
    assert play(tmp_path / "r.npz", mode) == play(tmp_path / "r.npz", mode)
