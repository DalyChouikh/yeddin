from types import SimpleNamespace

import numpy as np
import pytest

from yeddin.application.engine import IDLE_AFTER_MS, IDLE_EVERY, MAX_CONSECUTIVE_MISSES, TrackingEngine, to_rgb, zoomed
from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.session import Session
from yeddin.domain.hand import NUM_LANDMARKS, Hand, Handedness
from yeddin.domain.ports import FrameSourceError


class FakeSource:
    rate = 30.0

    def __init__(self, frames):
        self.frames = list(frames)
        self.opened = self.closed = False

    def open(self):
        self.opened = True

    def read(self):
        return self.frames.pop(0) if self.frames else None

    def close(self):
        self.closed = True

    @property
    def description(self):
        return "fake"


class FakeTracker:
    def __init__(self):
        self.seen, self.wanted, self.both = [], [], []
        self.closed = False

    def detect(self, rgb, timestamp_ms, wanted, *, both=False):
        self.wanted.append(wanted)
        self.both.append(both)
        self.seen.append((rgb.copy(), timestamp_ms))
        pts = np.zeros((NUM_LANDMARKS, 3), np.float32)
        return (Hand(pts, pts, Handedness.RIGHT, 0.95),)

    def close(self):
        self.closed = True


def _bgr_frame():
    frame = np.zeros((2, 3, 3), np.uint8)
    frame[0, 0] = (255, 0, 0)  # pure blue in BGR, top-left
    return frame


def test_to_rgb_converts_and_mirrors():
    frame = _bgr_frame()
    plain = to_rgb(frame, mirror=False)
    assert tuple(plain[0, 0]) == (0, 0, 255)
    mirrored = to_rgb(frame, mirror=True)
    assert tuple(mirrored[0, -1]) == (0, 0, 255)
    assert mirrored.flags["C_CONTIGUOUS"]


def test_zoomed_keeps_the_middle():
    frame = np.arange(8 * 12 * 3, dtype=np.uint8).reshape(8, 12, 3)
    assert zoomed(frame, 1.0) is frame
    assert (zoomed(frame, 2.0) == frame[2:6, 3:9]).all()


def test_step_runs_tracker_and_lifecycle():
    source, tracker = FakeSource([_bgr_frame(), _bgr_frame()]), FakeTracker()
    clock = iter([100, 133])
    with TrackingEngine(source, tracker, mirror=True, clock_ms=lambda: next(clock)) as engine:
        first = engine.step()
        second = engine.step()
    assert source.opened
    assert source.closed
    assert tracker.closed
    assert [t for _, t in tracker.seen] == [100, 133]
    assert first.tracking.hands[0].handedness is Handedness.RIGHT
    assert second.frame_rgb.shape == (2, 3, 3)
    assert second.inference_ms >= 0


def test_without_a_hand_it_searches_fewer_pictures_until_one_appears():
    class Comes(FakeTracker):
        there = False

        def detect(self, rgb, timestamp_ms, wanted, *, both=False):
            hands = super().detect(rgb, timestamp_ms, wanted)
            return hands if self.there else ()

    tracker, time = Comes(), iter(range(0, 1_000_000, 33))
    engine = TrackingEngine(FakeSource([_bgr_frame()] * 400), tracker, clock_ms=lambda: next(time))

    def searched(frames):
        before = len(tracker.seen)
        results = [engine.step() for _ in range(frames)]
        assert all(r is not None for r in results), "every picture is still shown"
        return len(tracker.seen) - before

    settle = IDLE_AFTER_MS // 33 + 1
    assert searched(settle) == settle, "a hand that leaves often comes back at once"
    assert searched(30 * IDLE_EVERY) == 30
    tracker.there = True
    assert searched(IDLE_EVERY) == 1, "noticed within a few pictures"
    assert searched(60) == 60
    tracker.there = False
    assert searched(settle - 1) == settle - 1


def test_other_settings_change_which_hand_is_looked_for():
    tracker = FakeTracker()
    left, right = (
        SimpleNamespace(
            mouse_hand=hand,
            enabled=True,
            speaking=False,
            set_enabled=lambda _: None,
            set_speaking=lambda _: None,
            close=lambda: None,
            update=lambda _: ControlStatus(ControlState.MOUSE),
        )
        for hand in (Handedness.LEFT, Handedness.RIGHT)
    )
    session = Session(TrackingEngine(FakeSource([_bgr_frame()] * 2), tracker, mouse_hand=Handedness.LEFT), left)
    session.step()
    session.replace_control(right)
    session.step()
    assert tracker.wanted == [Handedness.LEFT, Handedness.RIGHT]


def test_the_other_hand_is_looked_for_only_while_yeddin_is_awake():
    tracker, states = FakeTracker(), iter(("sleeping", "mouse", "swipe", "disabled", "mouse"))
    control = SimpleNamespace(update=lambda _: ControlStatus(ControlState(next(states))), close=lambda: None)
    session = Session(TrackingEngine(FakeSource([_bgr_frame()] * 5), tracker), control)
    for _ in range(5):
        session.step()
    assert tracker.both == [False, False, True, True, False]


def test_missing_frames_eventually_raise():
    engine = TrackingEngine(FakeSource([]), FakeTracker())
    for _ in range(MAX_CONSECUTIVE_MISSES - 1):
        assert engine.step() is None
    with pytest.raises(FrameSourceError):
        engine.step()


def test_tracker_closed_even_if_source_close_fails():
    class BadSource(FakeSource):
        def close(self):
            raise RuntimeError("boom")

    tracker = FakeTracker()
    engine = TrackingEngine(BadSource([]), tracker)
    with pytest.raises(RuntimeError):
        engine.close()
    assert tracker.closed
