"""The IPN experiment measures the raw model and its trial on different, explicit denominators."""

import numpy as np
import pytest
from pointing_report import Counts, Example, measure, report
from strangers import POINTING, Video

from yeddin.domain.hand import Handedness
from yeddin.infrastructure.bundled_models import POSE_MODEL, load_bundled


def test_only_held_out_clips_score_the_trial_and_missing_hands_count_against_coverage():
    points = np.zeros((6, 21, 3), np.float32)
    points[1] = np.nan
    video = Video("a_1", Handedness.RIGHT, points, np.array([POINTING] * 4 + [2, 0]))
    names = np.array(["point", "pinch_middle", "pinch_index", "pinch_middle", "pinch_middle"])
    counts = Counts()
    x = np.zeros((5, 63), np.float32)
    x[[0, 2, 3], 4 * 3] = 0.4  # thumb away from the middle fingertip
    x[1, 4 * 3 + 2] = 0.5  # depth alone does not count
    counts.add(video, x, names, None)
    assert counts == Counts(4, 3, 1, 1, 3, 2, 1)
    counts.add(video, x, names, np.array([True, True, True, True, False]))
    assert counts == Counts(8, 6, 2, 2, 6, 4, 2, 3, 1, 1, 2, 1, 1)


def test_practice_uses_only_the_first_sixty_tracked_examples():
    x = np.zeros((121, 63), np.float32)
    x[60:] = 1
    example = Example.learn(x)
    assert example.matches(x).sum() == 60
    with pytest.raises(ValueError, match="too few"):
        Example.learn(x[:59])


def test_practice_is_separate_from_scoring(monkeypatch, tmp_path):
    from handmaker import POINT, make_hand

    hand = make_hand(extended=POINT)
    points = np.repeat(hand.landmarks[None], 70, axis=0)

    def read(folder, name):
        n = 70 if name == "a_1" else 40
        return Video(name, hand.handedness, points[:n], np.full(n, POINTING))

    monkeypatch.setattr("strangers.load", read)
    counts = measure(tmp_path, ["a_2", "a_1"], load_bundled(POSE_MODEL))
    assert counts.tracked == 110
    assert counts.trial_tracked == 40


def test_a_partial_dataset_would_change_the_people_in_the_split(monkeypatch, tmp_path):
    monkeypatch.setattr("strangers.videos", lambda folder: ["a_1", "b_2"])
    with pytest.raises(ValueError, match="50"):
        report(tmp_path)
