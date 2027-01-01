"""Zooming in by itself on somebody far from the camera."""

import numpy as np
import pytest

from handmaker import make_hand
from yeddin.application.detail import LARGE, Detail
from yeddin.application.framing import IDLE_EVERY, WHOLE, Framing, Still, View
from yeddin.domain.hand import Handedness
from yeddin.domain.ports import Face, FrameSourceError

RIGHT = Handedness.RIGHT
PALM = 0.09  # of ``make_hand``, in image heights


class Faces:
    """Whoever is there, as (x of the middle, y of the middle, width)."""

    def __init__(self, *people):
        self.people, self.closely = list(people), []

    def find(self, bgr, *, closely):
        self.closely.append(closely)
        tall = bgr.shape[1] / bgr.shape[0] * 1.3
        return tuple(Face(x - w / 2, y - w * tall / 2, w, w * tall) for x, y, w in self.people)


class Room:
    """Somebody in front of a camera, 30 pictures a second."""

    def __init__(self, *people, size=(640, 480), mirrored=False):
        self.faces = Faces(*people)
        self.framing = Framing(self.faces, mirrored=mirrored)
        self.size, self.now, self.awake = size, 1000, False
        self.moving = True

    def picture(self):
        picture = np.full((self.size[1], self.size[0], 3), 90, np.uint8)
        if self.moving:
            picture[:80, :80] = self.now // 33 % 2 * 200
        return picture

    def next(self, hand=None, *, idle=False):
        """One picture. ``hand``: (x, y, palm) in the camera's picture; it is found where the view holds it."""
        self.now += 33
        view = self.framing.look(self.now, self.picture(), idle=idle, awake=self.awake)
        if view is not None:
            self.framing.saw(self.now, view, self.seen(view, hand), RIGHT, awake=self.awake)
        self.framing.show(self.now)
        return view

    def seen(self, view, hand):
        if hand is None:
            return ()
        x, y, palm = hand
        x, y = (x - view.left) / view.width, (y - view.top) / view.height
        palm = palm * self.size[0] / self.size[1] / view.height
        if not (0 < x < 1 and 0 < y < 1) or palm < 0.06:
            return ()
        return (make_hand(image_xy=(x, y), scale=palm / PALM),)

    def run(self, seconds, hand=None, **how):
        return [self.next(hand, **how) for _ in range(round(seconds * 30))]


FAR = (0.3, 0.4, 0.045)  # a face 3 m away, left of the middle
NEAR = (0.5, 0.4, 0.2)


def test_near_the_camera_it_is_the_whole_picture_all_the_time():
    room = Room(NEAR)
    assert {*room.run(5)} == {WHOLE}
    assert {*room.run(5, (0.3, 0.5, 0.12))} == {WHOLE}
    assert {*room.run(5, idle=True)} == {WHOLE, None}
    assert not any(room.faces.closely), "the quick look is enough"
    assert room.framing.shown == WHOLE


def test_near_the_camera_it_searches_as_many_pictures_as_without_zoom():
    def searched(framing):
        pictures = [np.full((480, 640, 3), 90, np.uint8)] * 90
        return [framing.look(i * 33, p, idle=i > 30, awake=False) is not None for i, p in enumerate(pictures)]

    assert searched(Framing(Faces(NEAR), mirrored=False)) == searched(Still())


def test_far_away_it_comes_closer_to_the_person():
    room = Room(FAR)
    view = room.run(1)[-1]
    assert view.width == pytest.approx(8 * 0.045)
    assert view.middle[0] == pytest.approx(0.3, abs=0.01)
    assert view.width / view.height == pytest.approx(1), "the same shape as the whole picture"
    assert room.framing.closeness == pytest.approx(1 / (8 * 0.045))


def test_it_stays_inside_the_picture():
    view = Room((0.05, 0.05, 0.045)).run(1)[-1]
    assert (view.left, view.top) == (0, 0)


def test_the_view_stands_still_while_a_hand_is_used():
    room = Room(FAR)
    view = room.run(1)[-1]
    hand = (0.25, 0.5, 0.035)
    room.awake = True
    room.run(0.5, hand)
    room.faces.people = [(0.6, 0.4, 0.09)]
    looks = len(room.faces.closely)
    assert {*room.run(5, hand)} == {view}
    assert len(room.faces.closely) == looks, "and nobody looks for faces"
    after = room.run(2)
    assert after[0] == view, "a hand lost for a moment"
    assert after[-1].middle[0] == pytest.approx(0.6, abs=0.01), "the person had moved"


def test_small_movements_of_the_head_change_nothing():
    room = Room(FAR)
    view = room.run(1)[-1]
    room.faces.people = [(0.31, 0.41, 0.048)]
    assert {*room.run(2)} == {view}


def test_somebody_who_turns_away_is_still_there():
    room = Room(FAR)
    view = room.run(1)[-1]
    room.faces.people = []
    assert {*room.run(8)} == {view}
    assert room.run(8)[-1] == WHOLE


def test_a_face_on_the_wall_doesnt_keep_a_near_hand_out():
    room = Room(FAR)
    room.run(1)
    views = room.run(1, (0.8, 0.5, 0.12), idle=True)
    assert views[-1] == WHOLE, "the hand isn't near that face"
    assert views.index(WHOLE) < IDLE_EVERY


def test_a_picture_of_somebody_tiny_is_nobody():
    assert {*Room((0.5, 0.5, 0.01)).run(2)} == {WHOLE}


def test_two_people_take_turns_until_one_wakes_it():
    left, right = (0.25, 0.4, 0.05), (0.75, 0.4, 0.05)
    room = Room(left, right)
    sides = {round(v.middle[0], 1) for v in room.run(4)[30:]}
    assert len(sides) == 2
    assert room.framing.shown.width > 0.8, "the preview shows both"
    hand = (0.72, 0.5, 0.035)
    assert room.run(2, hand)[-1].middle[0] == pytest.approx(0.75, abs=0.01)
    room.awake = True
    room.run(2, hand)
    assert {round(v.middle[0], 2) for v in room.run(3)} == {0.75}, "the other one isn't looked at any more"


def test_a_hand_that_only_lies_there_doesnt_keep_the_other_person_out():
    room = Room((0.25, 0.4, 0.05), (0.75, 0.4, 0.05))
    views = room.run(12, (0.27, 0.6, 0.035))
    assert any(v.middle[0] > 0.6 for v in views[60:])


def test_without_a_face_it_searches_parts_and_comes_closer_to_the_hand():
    room = Room()
    assert {*room.run(1)} == {WHOLE}, "at once only the whole picture, as ever"
    hand = (0.7, 0.6, 0.03)
    views = room.run(2, hand, idle=True)
    assert views[0] in (None, WHOLE) or views[0].width == 0.5
    view = views[-1]
    assert view.width < 0.5
    assert view.left < hand[0] < view.left + view.width
    room.awake = True
    room.run(1, hand)
    assert {*room.run(1)} == {view}, "it may come back where it was"


def test_without_a_face_and_without_movement_only_the_whole_picture_is_searched():
    room = Room()
    room.moving = False
    room.run(3, idle=True)
    assert {*room.run(5, idle=True)} == {WHOLE, None}


def test_a_hand_near_the_camera_without_a_face_is_seen_in_the_whole_picture():
    room = Room()
    assert room.run(2, (0.7, 0.6, 0.12), idle=True)[-1] == WHOLE


@pytest.mark.parametrize("mirrored", [False, True])
def test_the_view_around_a_hand_leaves_it_room(mirrored):
    room = Room(mirrored=mirrored)
    hand = make_hand(image_xy=(0.5, 0.5), scale=0.06 / PALM)
    room.framing.look(1000, room.picture(), idle=True, awake=False)
    room.framing.saw(1000, View(0.25, 0.25, 0.5, 0.5), (hand,), RIGHT, awake=False)
    view = room.framing.look(1033, room.picture(), idle=True, awake=False)
    x = (0.5 - view.left) / view.width
    assert x == pytest.approx(0.325, abs=0.08), "a right hand is left of the middle, as the camera sees it"


def test_the_preview_glides():
    room = Room(FAR)
    widths = []
    for _ in range(60):
        room.next()
        widths.append(room.framing.shown.width)
    steps = -np.diff(widths)
    assert widths[0] == 1
    assert widths[-1] == pytest.approx(0.36)
    assert 0 < steps.max() < 0.2


def test_larger_pictures_show_the_same_view():
    """A camera with a wide sensor gives 640x480 by cutting off the sides."""
    room = Room(FAR)
    before = room.run(1)[-1]
    room.size = 1280, 720
    room.faces.people = []
    after = room.next()
    assert room.framing.whole == View(0.125, 0, 0.75, 1)
    assert after.width == pytest.approx(before.width * 0.75)
    assert after.middle[0] == pytest.approx(0.125 + 0.75 * before.middle[0])
    assert (after.width * 1280) / (after.height * 720) == pytest.approx(4 / 3)


def test_the_middle_of_the_picture():
    frame = np.arange(8 * 12 * 3, dtype=np.uint8).reshape(8, 12, 3)
    assert (Still().show(0).cut(frame) == frame).all()
    assert (Still(2.0).show(0).cut(frame) == frame[2:6, 3:9]).all()


# ------------------------------------------------------------------------------------------- larger pictures
class Camera:
    description = "a camera"

    def __init__(self, large_ms=33, *, fails=()):
        self.sizes, self.large_ms, self.fails = [], large_ms, fails

    def resize(self, width, height):
        self.sizes.append((width, height))
        if (width, height) in self.fails:
            raise FrameSourceError("gone")

    @property
    def every(self):
        return self.large_ms if self.sizes and self.sizes[-1] == LARGE else 33


def watched(camera, *moments, detail=None):
    """``moments``: (seconds, how close the view is, milliseconds since the last hand)."""
    detail, now = detail or Detail(camera, (640, 480)), 0
    for seconds, closeness, alone in moments:
        until = now + seconds * 1000
        while now < until:
            now += camera.every
            detail.update(now, closeness, alone_ms=alone)
    return camera.sizes


def test_near_the_camera_it_is_left_alone():
    assert watched(Camera(), (30, 1.0, 5000), (30, 1.3, 5000)) == []


def test_larger_pictures_for_somebody_far_away_and_small_ones_again():
    assert watched(Camera(), (20, 2.5, 5000)) == [LARGE]
    assert watched(Camera(), (20, 2.5, 5000), (5, 1.0, 5000)) == [LARGE], "not at once"
    assert watched(Camera(), (20, 2.5, 5000), (15, 1.0, 5000)) == [LARGE, (640, 480)]


def test_never_while_there_is_a_hand():
    assert watched(Camera(), (20, 2.5, 0)) == []
    assert watched(Camera(), (20, 2.5, 5000), (30, 1.0, 0)) == [LARGE]


def test_a_camera_that_is_slow_with_large_pictures():
    camera = Camera(large_ms=100)
    assert watched(camera, (60, 2.5, 5000)) == [LARGE, (640, 480)], "and it isn't asked again"


def test_a_dark_room_slows_both():
    camera = Camera(large_ms=70)
    Camera.every = property(lambda self: 70)
    try:
        assert watched(camera, (60, 2.5, 5000)) == [LARGE]
    finally:
        Camera.every = property(lambda self: self.large_ms if self.sizes and self.sizes[-1] == LARGE else 33)


def test_a_camera_without_large_pictures():
    assert watched(Camera(fails=[LARGE]), (60, 2.5, 5000)) == [LARGE, (640, 480)]
    with pytest.raises(FrameSourceError):
        watched(Camera(fails=[LARGE, (640, 480)]), (60, 2.5, 5000))


def test_a_camera_that_was_set_to_large_pictures_by_hand():
    camera = Camera()
    assert watched(camera, (30, 2.5, 5000), detail=Detail(camera, (1920, 1080))) == []
