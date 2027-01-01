from types import SimpleNamespace

import numpy as np
import pytest

from yeddin.application.engine import IDLE_AFTER_MS, MAX_CONSECUTIVE_MISSES, TrackingEngine, to_rgb
from yeddin.application.framing import IDLE_EVERY, WHOLE, View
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
            presenting=False,
            set_presenting=lambda _: None,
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


class _Fixed:
    """A framing that always gives the same view."""

    def __init__(self, view):
        self.view, self.saw_hands, self.closeness, self.aspect = view, [], 1 / view.width, 4 / 3

    def look(self, now, frame, *, idle, awake):
        return self.view

    def saw(self, now, view, hands, wanted, *, awake):
        self.saw_hands += hands

    def show(self, now):
        return self.view


@pytest.mark.parametrize("mirror", [False, True])
def test_a_hand_is_where_it_is_however_the_view_falls_on_the_pixels(mirror):
    """A view that moves by less than a pixel, or reaches beyond the picture, doesn't move the cursor."""
    spot = np.array((60, 50))  # a white dot in a picture of 120 x 90

    class Finds:
        def detect(self, rgb, timestamp_ms, wanted, *, both=False):
            y, x = np.argwhere(rgb[:, :, 0] > 200).mean(axis=0) + 0.5
            place = np.tile(np.float32((x / rgb.shape[1], y / rgb.shape[0], 0)), (NUM_LANDMARKS, 1))
            return (Hand(place, place, Handedness.RIGHT, 0.95, aspect=rgb.shape[1] / rgb.shape[0]),)

        def close(self): ...

    frame = np.zeros((90, 120, 3), np.uint8)
    frame[spot[1], spot[0]] = 255
    for view in (View(0.1, 0.1, 0.6123, 0.6123), View(0.1049, 0.1031, 0.6123, 0.6123), View(-0.2, -0.15, 0.95, 0.95)):
        framing = _Fixed(view)
        with TrackingEngine(FakeSource([frame]), Finds(), mirror=mirror, framing=framing) as engine:
            hand = engine.step().tracking.hands[0]
        x, y = (spot[0] + 0.5) / 120, (spot[1] + 0.5) / 90
        x, y = (x - view.left) / view.width, (y - view.top) / view.height
        assert hand.landmarks[0, :2] == pytest.approx((1 - x if mirror else x, y), abs=1e-4)
        assert hand.aspect == pytest.approx(4 / 3)


def test_the_log_says_how_close_the_view_is_but_not_all_the_time(caplog):
    caplog.set_level("INFO")
    framing, now = _Fixed(WHOLE), iter(range(0, 100_000, 100))
    frames = [np.zeros((9, 12, 3), np.uint8)] * 300
    with TrackingEngine(FakeSource(frames), FakeTracker(), framing=framing, clock_ms=lambda: next(now)) as engine:
        for i in range(300):
            framing.closeness = 1 + i / 100
            engine.step()
    told = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Zoom")]
    assert 2 <= len(told) <= 6
