"""A pinch lasts until the fingers open.

Seen from some sides a pinch looks like a fist: the index folds over the thumb in a hand that faces the camera, and with
the wrist bent the tracker draws the index curled in, although it is stretched out. But the 8 recorded fists that people
were asked to make began with 0.13 s of pinching at most. So a "fist" that follows a longer pinch, with nothing opened in between, is still that pinch: it doesn't mute
and it ends nothing (docs/DIFFICULTIES.md, 2027-01-01).
"""

from __future__ import annotations

import math
from dataclasses import replace

from yeddin.domain.geometry import HandFeatures
from yeddin.domain.gestures import Pose, PoseReading

_FROM_S = 0.3  # named a pinch for this long in all, since the fingers were last open
_OPENS_S = 0.1  # neither a pinch nor a fist for this long: they have opened
_UNSEEN_S = 0.3  # a hand gone for this long can have done anything
_PICTURE_S = 0.1  # a picture doesn't count for longer
_CLOSED = (Pose.PINCH_INDEX, Pose.PINCH_MIDDLE, Pose.FIST)
#: What such a "fist" is taken to measure, because the tracker has the index in the wrong place.
_CONTACT, _DISTANCE = 0.9, 0.1


class LastingPinch:
    def __init__(self, grace_s: float) -> None:
        self._grace_s = grace_s
        self._at = self._clear_at = -math.inf
        self._pinched = self._open = 0.0
        self.now = False  # what looks like a fist in this picture is still the pinch from before
        self.long = False  # and has looked like one for longer than an odd picture or two (``grace_s``)

    def update(self, now: float, reading: PoseReading) -> bool:
        """Whether this picture shows a pinch that only looks like a fist. Feed it every picture with the hand."""
        gone = now - self._at
        self._at = now
        if gone > _UNSEEN_S:
            self._pinched = self._open = 0.0
        step = min(gone, _PICTURE_S)
        self.now = reading.pose is Pose.FIST and self._pinched >= _FROM_S
        if not self.now:
            self._clear_at = now
        self.long = now - self._clear_at > self._grace_s
        if reading.pose is Pose.PINCH_INDEX:
            self._pinched, self._open = self._pinched + step, 0.0
        elif _apart(reading):
            self._open += step
            if self._open >= _OPENS_S:
                self._pinched = 0.0
        return self.now


def _apart(reading: PoseReading) -> bool:
    if reading.probabilities:
        return sum(reading.probabilities.get(p, 0.0) for p in _CLOSED) < 0.5
    return reading.pose not in _CLOSED


def still_pinched(features: HandFeatures, reading: PoseReading) -> tuple[HandFeatures, PoseReading]:
    """What the picture would say if it showed the pinch well."""
    chances = dict(reading.probabilities)
    if chances:
        chances[Pose.PINCH_INDEX] = chances.get(Pose.PINCH_INDEX, 0.0) + chances.pop(Pose.FIST, 0.0)
    features = replace(
        features,
        contact=None if features.contact is None else max(features.contact, _CONTACT),
        touch_index=min(features.touch_index, _DISTANCE),
        index_height=max(features.index_height, 0.0),
    )
    return features, PoseReading(Pose.PINCH_INDEX, chances)
