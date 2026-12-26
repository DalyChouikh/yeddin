"""The dataset builder (tools/build_dataset.py) on synthetic recordings."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from build_dataset import (
    BACK_UP,
    MOTION_CLASSES,
    POSE_CLASSES,
    RUN_UP,
    Samples,
    Source,
    build,
    followed,
    gone_and_back,
    load_manifest,
    motion_samples,
    named,
    pose_samples,
    replayed,
    run_up_samples,
    swipe_extent,
    swipe_extents,
    wind_up_samples,
    wound_up,
)

from handmaker import FIST, OPEN, make_hand
from yeddin.application.swipes import quickness
from yeddin.domain.features import MOTION_SECONDS, MOTION_STEPS, POSE_SIZE
from yeddin.domain.hand import Handedness, TrackingResult
from yeddin.infrastructure.recordings import NO_SEGMENT, LabelKind, Recording, RecordingWriter, Segment

FRAME_MS = 33
MOTION, POSE = LabelKind.MOTION, LabelKind.POSE
SEGMENTS = (
    Segment("fist/move", "fist", POSE, 2.0, "fist"),
    Segment("swipe_right/idle1", "idle", MOTION, 1.0, "hold still"),
    Segment("swipe_right/1", "swipe_right", MOTION, 2.0, "swipe right"),
)
# The swipe segment: still for 0.4 s, 0.3 image widths to the right in 0.3 s, still, back from 1.0 s.
SWIPE_START, SWIPE_END, RETURN_START, RETURN_END = 0.4, 0.7, 1.0, 1.4
PAUSE_S = MOTION_SECONDS + 0.6  # before the first segment, the hand moving to the right
CREATED = "2026-12-05T20:58:23"
PREFIX = "T1/20261205-205823"


def _swipe_x(s: float, distance: float) -> float:
    if s < SWIPE_START:
        return 0.3
    if s < SWIPE_END:
        return 0.3 + distance * (s - SWIPE_START) / (SWIPE_END - SWIPE_START)
    if s < RETURN_START:
        return 0.3 + distance
    return 0.3 + distance * max(0.0, 1 - (s - RETURN_START) / (RETURN_END - RETURN_START))


def _record(path: Path, *, distance: float = 0.3, participant: str = "T1", swipe_hand: str | None = None) -> Recording:
    writer = RecordingWriter(SEGMENTS, Handedness.RIGHT)
    t = 0
    for k in range(round(PAUSE_S * 1000 / FRAME_MS)):
        hand = make_hand(extended=OPEN, image_xy=(0.3 + 0.15 * k * FRAME_MS / 1000, 0.5))
        writer.add(TrackingResult(t, (hand,), 5.0), NO_SEGMENT)
        t += FRAME_MS
    for index, segment in enumerate(SEGMENTS):
        for k in range(round(segment.seconds * 1000 / FRAME_MS)):
            s = k * FRAME_MS / 1000
            if segment.kind is POSE:
                hand = make_hand(extended=FIST, image_xy=(0.4 + 0.05 * s, 0.5))
            else:
                x = _swipe_x(s, distance) if segment.label == "swipe_right" else 0.3
                hand = make_hand(extended=OPEN, image_xy=(x, 0.5))
            writer.add(TrackingResult(t, (hand,), 5.0), index)
            t += FRAME_MS
    settings = {"camera": {"mirror": True}, "control": {"dominant_hand": "Right"}}
    meta = {"participant": participant, "created": CREATED, "frame_size": (640, 480), "settings": settings}
    if swipe_hand is not None:
        meta["swipe_hand"] = swipe_hand
    writer.save(path, meta)
    return Recording.load(path)


ROW = (Segment("swipe_right/row", "swipe_right", MOTION, 6.0, "swipe right 3 times in a row"),)
ROW_SWIPES = 3
CYCLE_S = 1.6  # each swipe in the row: still, the swipe (0.3 s), held, back (0.4 s), still


def _row_x(s: float) -> float:
    """The knuckle position in the row: 3 swipes to the right, the hand coming back between them, with a slow drift
    towards the right before each one (measured in real pauses, it must not count as the swipe's start)."""
    n, c = divmod(s, CYCLE_S)
    if n >= ROW_SWIPES:
        return 0.3
    drift = 0.02 * min(c, 0.3) / 0.3
    if c < 0.3:
        return 0.3 + drift
    if c < 0.6:
        return 0.32 + 0.3 * (c - 0.3) / 0.3
    if c < 0.9:
        return 0.62
    if c < 1.3:
        return 0.62 - 0.32 * (c - 0.9) / 0.4
    return 0.3


def _record_row(path: Path, pause_after: bool = False) -> Recording:
    writer = RecordingWriter(ROW, Handedness.RIGHT)
    t = 0
    for _ in range(round(PAUSE_S * 1000 / FRAME_MS)):
        writer.add(TrackingResult(t, (make_hand(extended=OPEN, image_xy=(0.3, 0.5)),), 5.0), NO_SEGMENT)
        t += FRAME_MS
    for k in range(round(ROW[0].seconds * 1000 / FRAME_MS)):
        hand = make_hand(extended=OPEN, image_xy=(_row_x(k * FRAME_MS / 1000), 0.5))
        writer.add(TrackingResult(t, (hand,), 5.0), 0)
        t += FRAME_MS
    for k in range(round(PAUSE_S * 1000 / FRAME_MS) if pause_after else 0):  # one more swipe, after the row's time
        hand = make_hand(extended=OPEN, image_xy=(_row_x(k * FRAME_MS / 1000), 0.5))
        writer.add(TrackingResult(t, (hand,), 5.0), NO_SEGMENT)
        t += FRAME_MS
    settings = {"camera": {"mirror": True}, "control": {"dominant_hand": "Right"}}
    writer.save(path, {"participant": "T1", "created": CREATED, "frame_size": (640, 480), "settings": settings})
    return Recording.load(path)


def test_every_swipe_in_a_row_is_found(tmp_path: Path) -> None:
    rec = _record_row(tmp_path / "row.npz")
    extents = swipe_extents(rec, 0)
    assert len(extents) == ROW_SWIPES
    start = rec.t_ms[rec.segment == 0][0]
    for n, (onset, done, back) in enumerate(extents):
        cycle = start + n * CYCLE_S * 1000
        assert cycle + 300 <= onset <= cycle + 400  # the fast part, not the drift before it
        assert cycle + 500 <= done <= cycle + 600
        assert cycle + 900 <= back <= cycle + 1000


def test_a_row_gives_its_swipes_and_the_hand_coming_back_between_them(tmp_path: Path) -> None:
    rec = _record_row(tmp_path / "row.npz")
    out = Samples()
    stats = motion_samples(rec, PREFIX, frozenset({MOTION}), out)
    assert stats.row_swipes == ROW_SWIPES
    assert stats.dropped == []
    extents = swipe_extents(rec, 0)
    swipes = [x for x, y in zip(out.x, out.y, strict=True) if MOTION_CLASSES[y] == "swipe_right"]
    assert len(swipes) >= 2 * ROW_SWIPES
    returns = [x for x, y, g in zip(out.x, out.y, out.group, strict=True) if g.endswith("/row") and y == 0]
    assert stats.returns == len(returns) > 0
    for window in returns:  # each ends with the hand back or coming back, never inside the next swipe
        wrist_x = window[:, 0]
        assert wrist_x[-1] < wrist_x.max() - 0.1 * (wrist_x.max() - wrist_x.min())
    assert extents[-1][2] < rec.t_ms[-1]


def test_swipe_extent_finds_the_swipe_and_the_return(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")
    extent = swipe_extent(rec, 2)
    assert extent is not None
    start = rec.t_ms[rec.segment == 2][0]
    onset, done, back = (v - start for v in extent)
    assert SWIPE_START * 1000 <= onset <= (SWIPE_START + 0.1) * 1000
    assert (SWIPE_END - 0.1) * 1000 <= done <= SWIPE_END * 1000
    assert RETURN_START * 1000 <= back <= (RETURN_START + 0.1) * 1000


def _by_group(out: Samples, label: str) -> dict[str, list[np.ndarray]]:
    groups: dict[str, list[np.ndarray]] = {}
    for x, y, g in zip(out.x, out.y, out.group, strict=True):
        if MOTION_CLASSES[y] == label:
            groups.setdefault(g, []).append(x)
    return groups


def test_swipe_windows_hold_the_swipe_and_not_the_return(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")
    out = Samples()
    stats = motion_samples(rec, PREFIX, frozenset({MOTION}), out)
    assert stats.dropped == []
    swipes = _by_group(out, "swipe_right")[f"{PREFIX}/swipe_right/1"]
    assert len(swipes) >= 3
    for window in swipes:
        wrist_x = window[:, 0]
        assert wrist_x[-1] - wrist_x[0] > 0.5  # the whole swipe, in palm lengths
        swipe = wrist_x.max() - wrist_x[0]
        assert wrist_x[-1] >= wrist_x.max() - 0.1 * swipe  # at most 10% of the way back
    # pose segments are not used for motion here; returns and pauses are. The 1 s idle is shorter than a window.
    assert set(_by_group(out, "none")) == {f"{PREFIX}/swipe_right/1", f"{PREFIX}/pause1"}


def test_a_wind_up_goes_the_other_way_and_ends_where_the_swipe_starts(tmp_path: Path) -> None:
    rec = _record(tmp_path / "rec.npz")
    i = next(i for i, s in enumerate(rec.segments) if s.label == "swipe_right")
    onset, done, back = swipe_extent(rec, i)
    wound, begins = wound_up(rec, i, (onset, done, back), share=0.5, lead_ms=300, hold_ms=0)
    moved = (wound.image - rec.image)[:, 9, 0]
    t = rec.t_ms
    assert begins == onset - 300
    assert np.allclose(moved[(t <= begins) | (t >= max(done, onset + 150))], 0, atol=1e-6)
    assert moved[np.argmin(np.abs(t - onset))] == pytest.approx(-0.5 * 0.3, rel=0.15), "half of the swipe, to the left"


def test_a_wind_up_is_none_and_the_swipe_after_it_is_one(tmp_path: Path) -> None:
    rec, out = _record(tmp_path / "rec.npz"), Samples()
    wind_up_samples(rec, PREFIX, out)
    kinds = {(g.split("/")[-1].rstrip("0123456789"), MOTION_CLASSES[y]) for g, y in zip(out.group, out.y, strict=True)}
    assert {("before", "none"), ("wound", "swipe_right")} <= kinds
    assert not any(kind in ("before", "winding") and label != "none" for kind, label in kinds)


def _record_down(path: Path) -> Recording:
    """A cued swipe down: 0.3 image heights in 0.3 s, back from 1.0 to 1.4 s."""
    writer = RecordingWriter((Segment("swipe_down/1", "swipe_down", MOTION, 2.0, "swipe down"),), Handedness.RIGHT)
    for k in range(round((PAUSE_S + 3.0) * 1000 / FRAME_MS)):
        s = k * FRAME_MS / 1000 - PAUSE_S
        hand = make_hand(extended=OPEN, image_xy=(0.5, _swipe_x(max(s, 0.0), 0.3)))
        writer.add(TrackingResult(k * FRAME_MS, (hand,), 5.0), 0 if 0 <= s < 2.0 else NO_SEGMENT)
    settings = {"camera": {"mirror": True}, "control": {"dominant_hand": "Right"}}
    writer.save(path, {"participant": "T1", "created": CREATED, "frame_size": (640, 480), "settings": settings})
    return Recording.load(path)


def test_a_swipe_down_can_be_replayed_at_another_pace(tmp_path: Path) -> None:
    rec = _record_down(tmp_path / "down.npz")
    moments = gone_and_back(rec, 0)
    assert moments is not None
    assert np.diff(moments) == pytest.approx([300, 300, 400], abs=70)
    slow, (arrives, leaves, back) = replayed(rec, moments, (600.0, 200.0, 100.0), creep=0.0)
    assert (arrives, leaves, back) == (600, 800, 900)
    y = np.interp([0, 300, 600, 800, 900], slow.t_ms, followed(slow.image)) - followed(rec.image)[70]
    assert y == pytest.approx([0, 0.15, 0.3, 0.3, 0], abs=0.04)


def test_a_flick_up_after_a_run_up_is_one_and_the_hand_coming_back_up_is_none(tmp_path: Path) -> None:
    out = Samples()
    run_up_samples(_record_down(tmp_path / "down.npz"), PREFIX, out)
    kinds = {(g.split("/")[-1].rstrip("0123456789"), MOTION_CLASSES[y]) for g, y in zip(out.group, out.y, strict=True)}
    assert kinds == {(RUN_UP, "swipe_up"), (BACK_UP, "none")}


def test_the_faster_the_way_up_and_the_slower_the_way_down_the_more_it_is_a_flick() -> None:
    assert quickness(8, 4) > quickness(8, 8) > quickness(4, 4) > quickness(4, 8)


def test_the_hand_coming_back_is_not_a_swipe(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")
    out = Samples()
    stats = motion_samples(rec, PREFIX, frozenset({MOTION}), out)
    returns = _by_group(out, "none")[f"{PREFIX}/swipe_right/1"]
    assert stats.returns == len(returns) >= 5
    for window in returns:
        wrist_x = window[:, 0]
        assert wrist_x[-1] < wrist_x.max() - 0.1 * (wrist_x.max() - wrist_x.min())  # clearly on its way back


def test_the_pause_right_after_a_row_is_left_out(tmp_path: Path) -> None:
    rec = _record_row(tmp_path / "row.npz", pause_after=True)
    out = Samples()
    stats = motion_samples(rec, PREFIX, frozenset({MOTION}), out)
    assert stats.row_tails == 1
    assert set(_by_group(out, "none")) == {f"{PREFIX}/swipe_right/row", f"{PREFIX}/pause1"}  # not pause2


def test_pauses_between_steps_are_not_swipes(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")
    out = Samples()
    stats = motion_samples(rec, PREFIX, frozenset({MOTION}), out)
    expected = int((PAUSE_S - MOTION_SECONDS) / 0.1) + 1
    assert abs(stats.pauses - expected) <= 1
    assert len(_by_group(out, "none")[f"{PREFIX}/pause1"]) == stats.pauses
    out = Samples()
    assert motion_samples(rec, PREFIX, frozenset({POSE}), out).pauses == 0  # only where motions are used


def test_none_windows_stay_inside_their_segment(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")
    out = Samples()
    motion_samples(rec, PREFIX, frozenset({POSE}), out)
    assert set(out.group) == {f"{PREFIX}/fist/move"}
    assert set(out.y) == {MOTION_CLASSES.index("none")}
    expected = int((SEGMENTS[0].seconds - MOTION_SECONDS) / 0.1) + 1
    assert abs(len(out.x) - expected) <= 1


def test_a_wrist_flick_is_a_swipe(tmp_path: Path) -> None:
    """The knuckles move 0.04 of the image, under the minimum, but the fingertips swing 0.25: still a swipe."""
    writer = RecordingWriter(SEGMENTS[2:], Handedness.RIGHT)
    for k in range(round(SEGMENTS[2].seconds * 1000 / FRAME_MS)):
        s = k * FRAME_MS / 1000
        swing = (_swipe_x(s, 0.3) - 0.3) / 0.3  # 0 -> 1 -> 0, the timing of the usual swipe
        hand = make_hand(extended=OPEN, image_xy=(0.3 + 0.04 * swing, 0.5))
        points = hand.landmarks.copy()
        points[[8, 12, 16, 20], 0] += 0.21 * swing
        writer.add(TrackingResult(k * FRAME_MS, (replace(hand, landmarks=points),), 5.0), 0)
    settings = {"camera": {"mirror": True}, "control": {"dominant_hand": "Right"}}
    writer.save(
        tmp_path / "flick.npz",
        {"participant": "T1", "created": CREATED, "frame_size": (640, 480), "settings": settings},
    )
    rec = Recording.load(tmp_path / "flick.npz")
    assert swipe_extent(rec, 0) is not None
    assert len(swipe_extents(rec, 0)) == 1


def test_a_swipe_that_hardly_moves_is_left_out(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz", distance=0.03)
    out = Samples()
    dropped = motion_samples(rec, PREFIX, frozenset({MOTION}), out).dropped
    assert len(dropped) == 1
    assert dropped[0].startswith(f"{PREFIX}/swipe_right/1: moved less")
    assert "swipe_right" not in {MOTION_CLASSES[y] for y in out.y}


def test_skipped_segments_give_no_samples(tmp_path: Path) -> None:
    rec = _record(tmp_path / "r.npz")  # segments: fist/move, swipe_right/idle1, swipe_right/1
    poses, motions = Samples(), Samples()
    pose_samples(rec, PREFIX, poses, skip=frozenset({"fist/move"}))
    motion_samples(rec, PREFIX, frozenset({POSE, MOTION}), motions, skip=frozenset({"fist/move", "swipe_right/1"}))
    assert poses.x == []
    assert not any(g.endswith(("fist/move", "swipe_right/1")) for g in motions.group)
    assert motions.x  # the pauses are still used
    patterned = Samples()
    motion_samples(rec, PREFIX, frozenset({MOTION}), patterned, skip=frozenset({"swipe_*/idle*"}))
    assert not any(g.endswith("idle1") for g in patterned.group)
    assert any(g.endswith("swipe_right/1") for g in patterned.group)


def test_build_writes_the_dataset(tmp_path: Path) -> None:
    _record(tmp_path / "a.npz", participant="T1")
    _record(tmp_path / "b.npz", participant="T2")
    sources = [Source("a.npz", frozenset({POSE})), Source("b.npz", frozenset({MOTION}))]
    meta = build(sources, tmp_path, tmp_path / "out" / "ds.npz")
    with np.load(tmp_path / "out" / "ds.npz") as z:
        assert z["pose_x"].shape[1:] == (POSE_SIZE,)
        assert z["motion_x"].shape[1:] == (MOTION_STEPS, POSE_SIZE)
        assert set(z["pose_y"]) == {POSE_CLASSES.index("fist")}
        assert {g.rsplit("/", 2)[0] for g in z["pose_group"]} == {PREFIX}
        assert {g.split("/")[0] for g in z["motion_group"] if not g.endswith("fist/move")} == {"T2"}
        assert json.loads(str(z["meta"]))["sources"] == meta["sources"]
    assert [s["session"] for s in meta["sources"]] == [PREFIX, "T2/20261205-205823"]  # type: ignore[attr-defined]


def test_manifest(tmp_path: Path) -> None:
    path = tmp_path / "m.toml"
    path.write_text('[[recording]]\nfile = "a.npz"\nuse = ["pose", "motion"]\nnote = "x"\n', encoding="utf-8")
    assert load_manifest(path) == [Source("a.npz", frozenset({POSE, MOTION}), "x")]
    path.write_text('[[recording]]\nfile = "a.npz"\nuse = ["pose"]\nskip = ["relaxed/move"]\n', encoding="utf-8")
    assert load_manifest(path)[0].skip == frozenset({"relaxed/move"})
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="no recording"):
        load_manifest(path)


def test_in_pointing_sessions_the_hand_held_before_a_swipe_is_a_point(tmp_path: Path) -> None:
    for swipe_hand, points in ((None, 0), ("open", 0), ("point", 1)):
        rec = _record(tmp_path / f"{swipe_hand}.npz", swipe_hand=swipe_hand)
        out = Samples()
        pose_samples(rec, PREFIX, out)
        labels = [POSE_CLASSES[y] for y in out.y]
        idle_frames = int((rec.segment == 1).sum())
        assert labels.count("point") == points * idle_frames
        assert labels.count("fist") == int((rec.segment == 0).sum())


def test_a_packed_recording_is_named_by_its_file() -> None:
    wanted = {"participant": "P2", "created": "20261207-160425"}
    assert named("recordings/rec-P2-motions-point-20261207-160425.npz") == wanted
    assert named("something.npz") == {}
