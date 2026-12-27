"""The part of the picture that drives the screen comes along with a hand that stays outside it."""

import pytest

from handmaker import POINT, make_hand
from test_mouse_control import Harness
from yeddin.application.mouse_control import region_in_image, view_region
from yeddin.application.reach import STAYS_S, Reach
from yeddin.core.settings import ControlSettings
from yeddin.domain.hand import Handedness

PICTURE = 1 / 30
DESK = (0.45, 0.28, 0.90, 0.60)


class Moves:
    """A hand in the picture (0..1), and the place on the screen (0..1) that belongs to it."""

    def __init__(self, region=DESK, aspect=1.6):
        self.reach, self.aspect, self.t = Reach(region, aspect), aspect, 0.0

    def to(self, x, y, seconds=PICTURE):
        for _ in range(max(1, round(seconds / PICTURE))):
            self.t += PICTURE
            place = self.reach.follow(self.t, self.reach.measure(x, y))
        return pytest.approx((place[0] / self.aspect, place[1]), abs=1e-6)


def test_inside_it_nothing_moves():
    m = Moves()
    for x, y, place in ((0.45, 0.28, (0, 0)), (0.90, 0.60, (1, 1)), (0.675, 0.44, (0.5, 0.5)), (0.45, 0.60, (0, 1))):
        assert m.to(x, y, seconds=1.0) == place


def test_a_hand_that_rests_below_takes_it_along_and_reaches_the_whole_screen_from_there():
    m = Moves()
    assert m.to(0.675, 0.85, seconds=0.5) == (0.5, 1.0)
    assert m.to(0.675, 0.69) == (0.5, 0.5)
    assert m.to(0.675, 0.53, seconds=0.5) == (0.5, 0.0), "the top, without going up to where it was"
    assert m.to(0.675, 0.33, seconds=0.5) == (0.5, 0.0)
    assert m.to(0.675, 0.65) == (0.5, 1.0), "and back up with the hand"


def test_sideways_too():
    m = Moves()
    assert m.to(0.25, 0.44, seconds=0.5) == (0.0, 0.5)
    assert m.to(0.70, 0.44) == (1.0, 0.5)


def test_a_misplaced_hand_moves_nothing():
    m = Moves()
    m.to(0.675, 0.44, seconds=1.0)
    for _ in range(5):
        m.to(0.2, 0.9, seconds=STAYS_S - PICTURE)
        assert m.to(0.675, 0.44, seconds=0.3) == (0.5, 0.5)


def test_what_the_hand_did_before_it_let_go_does_not_count():
    m = Moves()
    m.to(0.675, 0.85, seconds=STAYS_S - PICTURE)
    m.reach.let_go()
    m.to(0.675, 0.85)
    assert m.to(0.675, 0.44) == (0.5, 0.5)


def test_it_stays_inside_the_picture_so_that_no_edge_needs_a_hand_that_is_not_seen():
    m = Moves()
    assert m.to(0.99, 0.99, seconds=0.5) == (1.0, 1.0)
    assert m.to(0.92, 0.93) == (1.0, 1.0)
    m.to(0.01, 0.01, seconds=0.5)
    assert m.to(0.08, 0.08) == (0.0, 0.0)


def test_a_part_as_large_as_the_picture_stays_where_it_is():
    region = (0.02, 0.02, 0.98, 0.98)
    m = Moves(region)
    m.to(0.0, 1.0, seconds=0.5)
    assert m.to(0.5, 0.5) == (0.5, 0.5)


@pytest.mark.parametrize("side", list(Handedness))
def test_with_the_arm_at_rest_the_cursor_gets_to_the_top_of_the_screen(side):
    h = Harness(dominant_hand=side, region_left=0.45, region_right=0.90, region_top=0.28, region_bottom=0.60)
    left, _, right, _ = view_region(h.settings)
    middle = (left + right) / 2
    h.wake(side)

    def at(y, seconds):
        return h.feed(make_hand(extended=POINT, handedness=side, image_xy=(middle, y)), seconds=seconds).cursor

    at(0.60, 0.5)
    for k in range(20):
        at(0.60 + 0.015 * k, 1 / 30)
    assert at(0.90, 0.5)[1] == pytest.approx(1.0, abs=0.02)
    for k in range(20):
        at(0.90 - 0.017 * k, 1 / 30)
    assert at(0.56, 0.5)[1] == pytest.approx(0.0, abs=0.02)


def test_the_settings_own_place_is_the_first_one():
    m = Moves(view_region(ControlSettings()))
    assert m.to(0.675, 0.44) == (0.5, 0.5)


@pytest.mark.parametrize("mirrored", [True, False])
def test_the_preview_is_told_where_the_part_is_now(mirrored):
    h = Harness(mirrored=mirrored, region_left=0.45, region_right=0.90, region_top=0.28, region_bottom=0.60)
    left, top, right, bottom = region_in_image(h.settings, mirrored=mirrored)
    h.wake()
    middle = (left + right) / 2
    assert h.feed(make_hand(extended=POINT, image_xy=(middle, 0.45)), seconds=0.3).region_moved == (0.0, 0.0)
    status = h.feed(
        make_hand(extended=POINT, image_xy=(middle - 0.35 if mirrored else middle + 0.35, 0.88)), seconds=0.6
    )
    x, y = status.region_moved
    side = left if mirrored else right
    assert side + x == pytest.approx(status.anchor[0], abs=0.01), "the hand is at its side"
    assert bottom + y == pytest.approx(status.anchor[1], abs=0.01), "and at its lower edge"
    assert top + y > top
