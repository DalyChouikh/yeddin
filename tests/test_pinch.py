"""When the thumb touches a fingertip (yeddin.application.pinch)."""

import pytest

from yeddin.application.pinch import MiddleTap, PinchDetector
from yeddin.core.settings import ControlSettings
from yeddin.domain.geometry import HandFeatures
from yeddin.domain.gestures import Pose, PoseReading

FRAME_S = 1 / 30


def fingers(index=1.0, middle=1.0, *, folded=False, height=1.0):
    return HandFeatures(
        index,
        middle,
        (False, True, False, False, False),
        touch_index=index,
        touch_middle=middle,
        folded=folded,
        index_height=height,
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
