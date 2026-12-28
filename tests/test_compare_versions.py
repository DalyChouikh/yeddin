"""What tools/compare_versions.py counts, and that it plays a recording through the real controller."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from compare_versions import OPPOSITE, PLAY, Desk, Score, code_of, play, quick_pinches_made, score, verdict
from evaluate_models import TestRecording
from pack_recordings import main as pack_main
from pack_recordings import pack, unpack

from handmaker import POINT, make_hand
from test_build_dataset import _record
from test_gesture_control import Rig
from yeddin.application.gesture_recognition import Recognition
from yeddin.domain.gestures import Pose
from yeddin.domain.hand import Handedness, TrackingResult
from yeddin.infrastructure.recordings import DISCARDED, LabelKind, Recording, RecordingWriter, Segment

FRAME_MS = 33


def _capture(path: Path) -> Recording:
    """A mouse capture: pointing for 2 s, then three quick pinches and one that is held."""
    steps = [Segment(n, n, LabelKind.POSE, 2.0, "") for n in ("point_still", "pinch_index")]
    writer = RecordingWriter(steps, Handedness.RIGHT)
    t = 0

    def hold(step: int, seconds: float, pinch: str | None = None) -> None:
        nonlocal t
        for _ in range(round(seconds * 1000 / FRAME_MS)):
            t += FRAME_MS
            writer.add(TrackingResult(t, (make_hand(extended=POINT, pinch=pinch),), 5.0), step)

    hold(0, 2.0)
    for seconds in (0.2, 0.3, 0.2, 1.0):
        hold(1, 0.6)
        hold(1, seconds, "index")
    hold(1, 0.6)
    settings = {"camera": {"mirror": True}, "control": {"dominant_hand": "Right"}}
    writer.save(path, {"frame_size": (640, 480), "settings": settings})
    return Recording.load(path)


def test_what_a_recording_of_swipes_counts(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")  # segments: 0 fist/move, 1 swipe_right/idle1, 2 swipe_right/1
    test = TestRecording("r.npz", frozenset({"motion"}))
    asked, idle = (int(rec.t_ms[rec.segment == i][0]) for i in (2, 1))
    actions = [
        (idle + 300, "swipe_up"),
        (asked + 300, PLAY),
        (asked + 500, "swipe_right"),
        (asked + 1500, "swipe_left"),  # the hand coming back
    ]
    assert score(rec, test, actions) == Score(asked=1, found=1, opposite=1, other=1, plays=1)
    assert score(rec, test, []) == Score(asked=1)


def test_what_a_mouse_capture_counts(tmp_path: Path) -> None:
    rec = _capture(tmp_path / "c.npz")
    test = TestRecording("c.npz", frozenset({"natural"}))
    pinching = int(rec.t_ms[rec.segment == 1][0])
    actions = [(500, PLAY), (600, "swipe_up"), (pinching + 900, PLAY), (pinching + 1800, PLAY)]
    assert score(rec, test, actions) == Score(other=1, plays=1, pinches=2)
    assert quick_pinches_made(rec) == 3


def test_a_recording_plays_through_the_whole_app(tmp_path: Path) -> None:
    _capture(tmp_path / "c.npz")
    assert all(action == PLAY for _, action in play(tmp_path / "c.npz"))


def test_every_swipe_is_noted_under_its_own_name() -> None:
    desk = Desk(notches=3)
    rig = Rig(pointer=desk, keys=desk, swipes_for="videos")
    rig.to_swipe()
    for name in OPPOSITE:
        rig.swipes.queue.append(Recognition(name, 0.99))
        rig.hold(Pose.POINT, 0.5)
    assert [action for _, action in desk.actions] == list(OPPOSITE)


def test_a_packed_recording_comes_back(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")
    rec.segment[:5] = DISCARDED
    rec.image[7:9] = np.nan
    unpack(pack(rec), tmp_path / "back.npz")
    back = Recording.load(tmp_path / "back.npz")
    assert back.t_ms.tolist() == (rec.t_ms - rec.t_ms[0]).tolist()
    assert back.segment.tolist() == rec.segment.tolist()
    assert back.found().tolist() == rec.found().tolist()
    assert np.nanmax(np.abs(back.image - rec.image)) <= 1 / 20000
    assert (back.mirrored, back.dominant_hand, back.aspect) == (rec.mirrored, rec.dominant_hand, rec.aspect)
    assert [(s.name, s.label, s.kind) for s in back.segments] == [(s.name, s.label, s.kind) for s in rec.segments]
    assert "participant" not in back.meta


@pytest.mark.parametrize(("option", "kept"), [([], "t.npz"), (["--training"], "r.npz")])
def test_the_test_and_the_training_recordings_are_packed_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, option: list[str], kept: str
) -> None:
    for name in ("r.npz", "t.npz"):
        _record(tmp_path / name)
    manifest, out, back = tmp_path / "m.toml", tmp_path / "p.zip", tmp_path / "back"
    manifest.write_text(
        '[[recording]]\nfile = "r.npz"\nuse = ["pose"]\n[[test]]\nfile = "t.npz"\nuse = ["pose"]\n', encoding="utf-8"
    )
    back.mkdir()
    common = ["pack", "--manifest", str(manifest), "--data", str(tmp_path)]
    for extra in ([*option, "--out", str(out)], ["--unpack", str(out), str(back)]):
        monkeypatch.setattr("sys.argv", [*common, *extra])
        assert pack_main() == 0
    assert [f.name for f in back.iterdir()] == [kept]


def test_the_verdict() -> None:
    before = Score(asked=10, found=8, opposite=2, plays=3, pinches=5)
    assert verdict(before, before) == "the same"
    assert verdict(before, Score(asked=10, found=8, opposite=0, plays=3, pinches=5)) == "better"
    assert verdict(before, Score(asked=10, found=7, opposite=2, plays=3, pinches=5)) == "worse"
    assert verdict(before, Score(asked=10, found=7, opposite=0, plays=0, pinches=5)).startswith("better in some")


def test_the_code_of_another_version_comes_from_git(tmp_path: Path) -> None:
    try:
        source = code_of("HEAD", tmp_path)
    except (OSError, RuntimeError) as exc:
        pytest.skip(str(exc))
    assert (source / "yeddin" / "application" / "swipes.py").is_file()


@pytest.mark.parametrize("pose", ["point", "open"])
def test_packing_keeps_the_swipe_pose_even_when_renamed(tmp_path, pose):
    rec = _record(tmp_path / "r.npz")
    rec.meta["swipe_hand"] = pose
    path = tmp_path / "rec-P2-motions-point-20261207-160425.npz"
    unpack(pack(rec), path)
    assert Recording.load(path).meta["swipe_hand"] == pose


@pytest.mark.parametrize(
    ("part", "expected"),
    [
        ("motions-point", "point"),
        ("motions-point-slow", "point"),
        ("all-point", "point"),
        ("poses-point", None),
        ("motions", None),
    ],
)
def test_earlier_packs_recover_only_recorded_pointing_swipes(tmp_path, part, expected):
    import io

    rec = _record(tmp_path / "r.npz")
    with np.load(io.BytesIO(pack(rec))) as z:
        arrays = dict(z)
    meta = json.loads(str(arrays["meta"]))
    del meta["swipe_hand"]
    old = io.BytesIO()
    np.savez(old, **{**arrays, "meta": json.dumps(meta)})
    path = tmp_path / f"rec-P2-{part}-20261207-160425.npz"
    unpack(old.getvalue(), path)
    assert Recording.load(path).meta.get("swipe_hand") == expected
