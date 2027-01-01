"""When Yeddin says that more light helps."""

import time

import numpy as np
import pytest

from test_engine import FakeSource, FakeTracker
from yeddin.application.engine import TrackingEngine
from yeddin.application.light import Lamp, LightWatch

BRIGHT, DARK = (np.full((48, 64, 3), v, np.uint8) for v in (110, 20))


def watched(seconds, picture=BRIGHT, *, every=33, waited=None, offers=30.0, watch=None, start=0):
    watch = watch or LightWatch()
    waited = every * 0.8 if waited is None else waited
    return [
        (t - start, watch.update(t, picture, waited_ms=waited, offers=offers))
        for t in range(start, start + int(seconds * 1000), every)
    ]


def test_an_ordinary_room_needs_nothing():
    assert not any(needed for _, needed in watched(20))


def test_a_dark_picture_does_once_the_camera_got_used_to_it():
    seen = watched(8, DARK)
    first = next(t for t, needed in seen if needed)
    assert 3900 <= first <= 4200
    assert all(needed for t, needed in seen if t >= first)


def test_a_camera_that_takes_half_the_pictures_it_offers():
    assert watched(8, every=67)[-1][1]


@pytest.mark.parametrize(
    "slow",
    [
        {"every": 67, "waited": 5},  # the computer is busy
        {"every": 67, "offers": 15.0},  # the camera can't do more
        {"every": 67, "offers": 0.0},  # it doesn't say
        {"every": 45},  # a little slower
    ],
)
def test_slow_for_another_reason(slow):
    assert not any(needed for _, needed in watched(20, **slow))


def test_it_notices_when_the_light_goes_on():
    watch = LightWatch()
    assert watched(8, DARK, watch=watch)[-1][1]
    assert not watched(7, BRIGHT, watch=watch, start=8000)[-1][1]


def test_a_computer_that_slept_is_no_dark_room():
    watch = LightWatch()
    watched(6, watch=watch)
    assert not watch.update(3_600_000, DARK, waited_ms=3_500_000, offers=30.0)
    assert not any(needed for _, needed in watched(8, watch=watch, start=3_600_033))


def test_the_engine_says_so_with_every_picture():
    clock = iter(range(0, 1_000_000, 33))
    engine = TrackingEngine(FakeSource([DARK] * 300), FakeTracker(), clock_ms=lambda: next(clock))
    results = [engine.step().needs_light for _ in range(300)]
    assert not results[0]
    assert results[-1]


def test_the_engine_measures_how_long_it_waits_for_the_camera():
    class Slow(FakeSource):
        def read(self):
            time.sleep(0.03)
            return super().read()

    clock = iter(range(0, 1_000_000, 58))
    engine = TrackingEngine(Slow([BRIGHT] * 75), FakeTracker(), clock_ms=lambda: next(clock))
    assert [engine.step().needs_light for _ in range(75)][-1]


def lit(*parts):
    """How many seconds each part lasts, whether more light is needed, and how bright the picture is; whether the lamp
    is on at the end of each."""
    lamp, now, on = Lamp(), 0.0, []
    for lasts, needed, brightness in parts:
        for _ in range(round(lasts * 10)):
            now += 0.1
            lamp.update(now, hand=True, needed=needed, brightness=brightness)
        on.append(lamp.on)
    return on


def test_the_lamp_isnt_put_out_by_its_own_light():
    assert lit((5, False, 120)) == [False]
    assert lit((5, True, 30), (60, False, 60)) == [True, True], "it is brighter because of the lamp"
    assert lit((5, True, 30), (5, False, 130)) == [True, False], "somebody has switched a real one on"
    assert lit((5, True, 30), (1, False, 130), (5, True, 30), (60, False, 130)) == [True, False, True, True], (
        "it was the lamp after all: no flicker"
    )
    assert lit((5, True, 30), (30, False, 130), (5, True, 30), (5, False, 130)) == [True, False, True, False]


def test_the_lamp_goes_out_without_a_hand_and_is_back_with_the_next():
    lamp = Lamp()
    seen = {t: lamp.update(float(t), hand=t in (40, 41), needed=True, brightness=20.0) for t in range(90)}
    assert all(seen[t] for t in range(30)), "somebody is about to raise a hand"
    assert not any(seen[t] for t in range(31, 40))
    assert all(seen[t] for t in range(40, 70))
    assert not seen[89]


def test_the_brightness_of_the_last_seconds_is_told():
    watch = LightWatch()
    for start, picture, told in ((0, BRIGHT, 110), (10_000, DARK, 20)):
        watched(8, picture, watch=watch, start=start)
        assert watch.brightness == pytest.approx(told, abs=1)
