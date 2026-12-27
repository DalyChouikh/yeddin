"""Static hand poses, and the rule-based classifier the trained pose model replaced (milestone 3). The rules are
kept for the tools that compare against them and for tests with drawn hands."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from yeddin.domain.geometry import HandFeatures
from yeddin.domain.hand import Hand


class Pose(StrEnum):
    """The values are the pose model's class names."""

    NONE = "none"
    OPEN_PALM = "open_palm"
    FIST = "fist"
    POINT = "point"
    TWO_FINGERS = "two_fingers"  # the V sign
    PINCH_INDEX = "pinch_index"
    PINCH_MIDDLE = "pinch_middle"
    THUMBS_UP = "thumbs_up"
    THUMBS_DOWN = "thumbs_down"
    RELAXED = "relaxed"

    @property
    def label(self) -> str:
        return _LABELS.get(self, self.value.replace("_", " ").capitalize())


_LABELS = {Pose.TWO_FINGERS: "V sign", Pose.PINCH_INDEX: "Index pinch", Pose.PINCH_MIDDLE: "Middle pinch"}


#: Poses that neither point nor pinch.
STILL = frozenset({Pose.FIST, Pose.OPEN_PALM, Pose.TWO_FINGERS, Pose.THUMBS_UP, Pose.THUMBS_DOWN})


@dataclass(frozen=True, slots=True)
class PoseReading:
    """What a classifier says about one frame: the pose it names and, from a trained model, how likely each pose is."""

    pose: Pose
    probabilities: Mapping[Pose, float] = field(default_factory=dict)

    def chance(self, pose: Pose) -> float | None:
        """The probability of ``pose``, or None from a classifier that only names a pose (the rules)."""
        return self.probabilities.get(pose, 0.0) if self.probabilities else None


#: Thumb-index distance (palm lengths) above which an open hand is not a half-closed pinch. Same value as the default
#: pinch release threshold. Measured: a relaxed open hand with the thumb near the index gave 0.56 (MediaPipe sample
#: photo), so 0.6 was too strict.
OPEN_PALM_MIN_PINCH = 0.45

#: Thumb-index distance (palm lengths, in the image) from which it is no index pinch, however sure the pose model is,
#: where nobody looked at the picture (``Hand.touch``): the model also names a finger that points down over a hanging
#: thumb one. Those measured 0.24-0.40, real ones 0.08-0.20 (5th to 95th percentile; docs/DIFFICULTIES.md, 2026-12-26).
NO_PINCH = 0.28

#: An index pinch in a hand that faces the camera: to the pose model it is a fist, because the index folds down. The
#: fingers touch, as above; the index tip isn't far below its knuckle (in palm lengths, half of the fists had it under
#: -0.36, half of these pinches above 0); and the thumb keeps away from the middle finger, across which a fist lays it.
FRONT_PINCH_HEIGHT, FRONT_PINCH_MIDDLE = -0.15, 0.42


def fingers_meet(features: HandFeatures) -> bool:
    """Do thumb and index touch in this frame? The picture tells, or, where nobody looked, their distance."""
    return features.touch_index <= NO_PINCH if features.contact is None else features.contact >= 0.5


def is_front_pinch(features: HandFeatures) -> bool:
    return (
        features.folded
        and fingers_meet(features)
        and features.index_height > FRONT_PINCH_HEIGHT
        and features.touch_middle > FRONT_PINCH_MIDDLE
    )


#: A fist: all four fingertips closer to the wrist than this (palm lengths, image). Measured on real recordings: a
#: held fist gave 0.83-0.90 for the index; pinches, drags and normal use never had all four below 1.2 for more than
#: 0.2 s, while the index alone went down to 0.87 during a held pinch, so one finger is not enough.
FIST_MAX_REACH = 1.1


class RulePoseClassifier:
    """Finger-extension rules on scale-invariant features. Implements the ``PoseClassifier`` port."""

    def read(self, hand: Hand, features: HandFeatures) -> PoseReading:
        return PoseReading(self.classify(hand, features))

    def classify(self, hand: Hand, features: HandFeatures) -> Pose:
        _thumb, index, middle, ring, pinky = features.extended
        if all(features.extended) and features.pinch_index > OPEN_PALM_MIN_PINCH:
            return Pose.OPEN_PALM
        if max(features.reach) < FIST_MAX_REACH:
            return Pose.FIST
        if index and not (middle or ring or pinky):
            return Pose.POINT
        return Pose.NONE
