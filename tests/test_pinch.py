"""When the thumb touches a fingertip (yeddin.application.pinch)."""

import pytest

from yeddin.application.pinch import MiddleTap, PinchDetector
from yeddin.core.settings import ControlSettings
from yeddin.domain.geometry import HandFeatures
from yeddin.domain.gestures import Pose, PoseReading

FRAME_S = 1 / 30


def fingers(index=1.0, middle=1.0, *, folded=False, height=1.0, contact=None):
    return HandFeatures(
        index,
        middle,
        (False, True, False, False, False),
        touch_index=index,
        touch_middle=middle,
        folded=folded,
        index_height=height,
        contact=contact,
    )


def model(pose, chance=0.97):
    others = {p: (1 - chance) / 8 for p in Pose if p is not pose and p is not Pose.NONE}
    return PoseReading(pose, others | {pose: chance})


class Fingers:
    """Frames at 30 a second for one detector."""

    def __init__(self, detector):
        self.detector, self.now = detector, 0.0

    def feed(self, features, reading, frames=1, speed=0.0):
        """The answer of each frame."""
        answers = []
        for _ in range(frames):
            self.now += FRAME_S
            answers.append(self.detector.update(self.now, features, reading, speed))
        return answers

    def open(self):
        return self.feed(fingers(), model(Pose.POINT), 3)


@pytest.fixture
def index():
    f = Fingers(PinchDetector(ControlSettings()))
    f.open()
    return f


@pytest.fixture
def middle():
    f = Fingers(MiddleTap())
    f.open()
    return f


# ------------------------------------------------------------------------------------------ the left button
def test_a_pinch_counts_in_its_third_frame(index):
    assert index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX, 0.7), 3) == [False, False, True]


def test_a_sure_pinch_of_a_still_hand_counts_in_its_second_frame(index):
    """A quick pinch at 30 pictures a second often has no third."""
    assert index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 2) == [False, True]
    index.open()
    assert index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 3, speed=1.0) == [False, False, True]


def test_one_frame_never_clicks(index):
    assert not any(index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX)))
    assert not any(index.open())


def test_quick_pinches_from_the_front_are_clicks_of_their_own(index):
    """Seen from the front the open fingers are only 0.32 apart, less than a held pinch may open from the side."""
    presses, held = 0, False
    for _ in range(4):
        for gap, pose, frames in ((0.32, Pose.POINT, 4), (0.12, Pose.PINCH_INDEX, 3)):
            for now_held in index.feed(fingers(index=gap, folded=True, height=0.0), model(pose), frames):
                presses += now_held and not held
                held = now_held
    assert presses == 4


def test_a_drag_may_open_a_little_more_than_a_click(index):
    index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 5)
    assert index.feed(fingers(index=0.28), model(Pose.PINCH_INDEX), 2) == [True, False]
    index.open()
    index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 30)
    assert all(index.feed(fingers(index=0.28), model(Pose.PINCH_INDEX), 5))


def test_a_folded_index_needs_a_calm_hand(index):
    """A hand that sinks into a loose fist looks the same, but moves."""
    folded = fingers(index=0.1, folded=True, height=0.0)
    assert not any(index.feed(folded, model(Pose.PINCH_INDEX, 0.7), 20, speed=1.8))
    index.open()
    assert index.feed(folded, model(Pose.PINCH_INDEX, 0.7), 3, speed=1.0)[-1]


def test_an_index_flicked_down_over_the_thumb_does_not_click(index):
    assert not any(index.feed(fingers(index=0.1, height=-0.5), model(Pose.PINCH_INDEX), 30))


def test_a_pinch_seen_from_the_side_counts_when_the_model_is_sure(index):
    """The fingertips look apart when the hand turns; the distance alone missed 4 of 9 recorded pinches."""
    assert index.feed(fingers(index=0.25), model(Pose.PINCH_INDEX), 3)[-1]


def test_a_finger_that_points_down_over_the_thumb_does_not_click(index):
    """The model is sure of a pinch, but the fingertips never met: 0.33 palm lengths apart in the middle."""
    assert not any(index.feed(fingers(index=0.33), model(Pose.PINCH_INDEX), 30))


def test_the_model_alone_does_not_click(index):
    assert not any(index.feed(fingers(index=0.7, middle=0.8), model(Pose.PINCH_INDEX, 0.99), 30))


def test_fingertips_that_only_overlap_in_the_image_do_not_click(index):
    """A hand that points at the camera: the thumb is in front of the index, not on it."""
    assert not any(index.feed(fingers(index=0.08), model(Pose.POINT), 30))


def test_a_flying_hand_does_not_click(index):
    assert not any(index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 5, speed=6.0))


def test_a_pinch_made_in_flight_counts_when_the_hand_has_slowed_down(index):
    index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 30, speed=6.0)
    assert index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 1) == [True]


def test_speed_does_not_drop_what_is_dragged(index):
    index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 3)
    assert all(index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 10, speed=9.0))
    assert all(index.feed(fingers(index=0.18), model(Pose.POINT), 10, speed=9.0)), "the model loses it, they touch"


def test_a_thumb_that_rests_near_the_index_does_not_click(index):
    """Nearer by a little than it already was: the fingers haven't closed, unless the model is sure."""
    index.feed(fingers(index=0.28), model(Pose.POINT), 30)
    assert not any(index.feed(fingers(index=0.15), model(Pose.PINCH_INDEX, 0.7), 30))


def test_one_bad_frame_does_not_let_go(index):
    index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 3)
    assert index.feed(fingers(index=0.9), model(Pose.POINT), 1) == [True]
    assert index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 1) == [True]
    assert index.feed(fingers(index=0.9), model(Pose.POINT), 2) == [True, False]


def test_with_all_fingers_together_the_nearer_one_is_meant(index):
    """In a drag with the fingers closed, the model often names the middle finger."""
    assert index.feed(fingers(index=0.1, middle=0.2), model(Pose.PINCH_MIDDLE), 3)[-1]
    index.open()
    assert not any(index.feed(fingers(index=0.2, middle=0.1), model(Pose.PINCH_MIDDLE), 10))


def test_after_a_fist_the_fingers_must_open_first(index):
    for _ in range(20):
        index.now += FRAME_S
        index.detector.watch(index.now, fingers(index=0.1), model(Pose.PINCH_INDEX))
    assert not any(index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 30))
    index.open()
    assert index.feed(fingers(index=0.1), model(Pose.PINCH_INDEX), 3)[-1]


def test_a_slow_camera_clicks_too():
    f = Fingers(PinchDetector(ControlSettings()))
    f.open()
    for held in (False, True):
        f.now += 0.1  # ten frames a second
        assert f.detector.update(f.now, fingers(index=0.1), model(Pose.PINCH_INDEX)) is held


def test_without_a_model_the_settings_decide(index):
    s, rules = ControlSettings(), PoseReading(Pose.POINT)
    assert not any(index.feed(fingers(index=s.pinch_on + 0.01), rules, 5))
    assert index.feed(fingers(index=s.pinch_on - 0.01), rules, 3)[-1]
    assert all(index.feed(fingers(index=s.pinch_off - 0.01), rules, 5))
    assert index.feed(fingers(index=s.pinch_off + 0.01), rules, 2) == [True, False]


# ------------------------------------------------------------------------------------------- the right click
# --------------------------------------------------------------------------- when the picture shows the touch
APART = fingers(0.5, contact=0.1)
NEAR, TOUCH = fingers(0.3, contact=0.1), fingers(0.3, contact=0.9)  # from the front both measure the same
#: Pointing, says the model, but it doesn't rule a pinch out. In real touches, it never did.
POINTING = PoseReading(Pose.POINT, {Pose.POINT: 0.7, Pose.PINCH_INDEX: 0.2, Pose.FIST: 0.1})


def test_the_picture_decides_not_the_distance(index):
    index.feed(APART, POINTING, 5)
    assert not any(index.feed(NEAR, model(Pose.PINCH_INDEX), 60))
    index.feed(APART, POINTING, 5)
    assert index.feed(TOUCH, POINTING, 2)[-1]
    assert not index.feed(NEAR, model(Pose.PINCH_INDEX), 2)[-1]


def test_fingers_that_did_not_come_nearer_do_not_click(index):
    """A thumb that rests beside the index can look like a touch for seconds."""
    index.feed(NEAR, POINTING, 20)
    assert not any(index.feed(TOUCH, model(Pose.PINCH_INDEX), 90))
    index.feed(APART, POINTING, 5)
    assert index.feed(TOUCH, POINTING, 3)[-1]


@pytest.mark.parametrize("seconds", [0.1, 0.5])
def test_quick_or_slow_the_fingers_come_nearer(index, seconds):
    frames = round(seconds / FRAME_S)
    for k in range(frames):
        index.feed(fingers(0.6 - 0.35 * k / frames, contact=0.1), POINTING)
    assert index.feed(fingers(0.25, contact=0.85), POINTING, 4)[-1]


def test_quick_pinches_seen_in_the_picture_are_clicks_of_their_own(index):
    clicks, before = 0, False
    for _ in range(5):
        for held in index.feed(APART, POINTING, 3) + index.feed(TOUCH, POINTING, 3):
            clicks += held and not before
            before = held
    assert clicks == 5


def test_one_wrong_picture_changes_nothing(index):
    index.feed(APART, POINTING, 10)
    assert not any(index.feed(TOUCH, POINTING) + index.feed(NEAR, POINTING, 5))
    index.feed(APART, POINTING, 5)
    index.feed(TOUCH, POINTING, 20)  # a drag
    assert all(index.feed(NEAR, POINTING) + index.feed(TOUCH, POINTING, 5))


def test_pictures_that_say_perhaps_never_click(index):
    assert not any(index.feed(fingers(0.2, contact=0.5), model(Pose.PINCH_INDEX), 90))


def test_what_the_model_rules_out_is_no_pinch_but_a_drag_goes_on(index):
    """Something else that touches, or points that aren't on the hand at all."""
    index.feed(APART, POINTING, 5)
    assert not any(index.feed(TOUCH, model(Pose.POINT), 30))
    assert index.feed(TOUCH, POINTING)[-1]
    assert all(index.feed(TOUCH, model(Pose.POINT), 30))


def test_fingers_that_open_let_go_though_the_picture_is_not_sure(index):
    index.feed(APART, POINTING, 5)
    assert index.feed(TOUCH, POINTING, 5)[-1]
    assert not index.feed(fingers(0.5, contact=0.6), POINTING, 3)[-1]
    index.feed(TOUCH, POINTING, 5)
    assert index.feed(fingers(0.35, contact=0.6), POINTING, 20)[-1]


def test_a_touch_seen_in_flight_counts_when_the_hand_has_slowed_down(index):
    index.feed(APART, POINTING, 5)
    assert not any(index.feed(TOUCH, model(Pose.PINCH_INDEX), 6, speed=6.0))
    assert index.feed(TOUCH, model(Pose.PINCH_INDEX), 1, speed=1.0) == [True]
    assert all(index.feed(TOUCH, model(Pose.PINCH_INDEX), 10, speed=6.0))  # a drag may be fast


def test_after_a_fist_the_fingers_must_be_seen_apart_first(index):
    for _ in range(10):
        index.now += FRAME_S
        index.detector.watch(index.now, TOUCH, model(Pose.FIST))
    assert not any(index.feed(TOUCH, POINTING, 20))
    index.feed(APART, POINTING, 3)
    assert index.feed(TOUCH, POINTING, 3)[-1]


def test_a_camera_of_ten_pictures_a_second_clicks_too():
    f = Fingers(PinchDetector(ControlSettings()))
    for features, expected in ((APART, False), (TOUCH, True), (APART, False)):
        for _ in range(3):
            f.now += 0.1
            held = f.detector.update(f.now, features, POINTING)
        assert held is expected


# --------------------------------------------------------------------------------------------- the right click
def test_the_right_click_comes_when_the_thumb_leaves_the_middle_finger(middle):
    assert not any(middle.feed(fingers(middle=0.12), model(Pose.PINCH_MIDDLE), 10))
    assert middle.detector.touching
    assert middle.feed(fingers(middle=0.5), model(Pose.POINT), 3) == [True, False, False]


def test_two_taps_are_two_right_clicks(middle):
    taps = 0
    for _ in range(2):
        taps += sum(middle.feed(fingers(middle=0.12), model(Pose.PINCH_MIDDLE), 4))
        taps += sum(middle.feed(fingers(middle=0.4), model(Pose.POINT), 3))
    assert taps == 2


def test_a_thumb_that_rests_on_the_middle_finger_never_right_clicks(middle):
    """Half of the people who point hold their thumb there, and the model names it a pinch now and then."""
    middle.feed(fingers(middle=0.2), model(Pose.PINCH_MIDDLE), 60)  # two seconds
    assert not any(middle.feed(fingers(middle=0.5), model(Pose.POINT), 5))


def test_the_thumb_passing_by_a_pointing_hand_never_right_clicks(middle):
    middle.feed(fingers(middle=0.15), model(Pose.POINT), 5)
    middle.feed(fingers(middle=0.12), model(Pose.PINCH_MIDDLE), 5, speed=5.0)
    assert not any(middle.feed(fingers(middle=0.6), model(Pose.POINT), 5))
