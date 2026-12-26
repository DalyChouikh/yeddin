"""Live gesture recognition with the trained models: a pose per frame, and swipes from the last moments of movement.

The inputs are computed by ``yeddin.domain.features``, exactly as in training. The same classes run in the app and
in ``tools/evaluate_models.py``, so the evaluation numbers describe what the app does.

Swipe decisions, measured by replaying recordings the model never trained on (docs/DIFFICULTIES.md):
- a swipe counts when the model gives it at least ``threshold`` probability (0.95 by default);
- after a swipe, the next one needs the model to have said "none" in between (re-arming) and ``cooldown_ms`` to
  have passed. Without re-arming, the end of the same movement, still inside the next window, counted again;
- for ``opposite_ms`` (2 s by default) after a swipe, the opposite direction doesn't count: bringing the hand back is
  the same movement as a swipe the other way, and was most of the swipes nobody made;
- with a ``PoseGate``, a swipe counts only if the hand held one of the swipe poses (index up) just before it. Swipes
  nobody made were real swipe-sized movements, so only a sign of intent separates them (docs/DIFFICULTIES.md,
  2026-12-07);
- with ``settle_ms``, a swipe is held that long before it counts: if, meanwhile, the opposite direction is named with
  a stroke bigger than the held one's whole stroke, the held one was the hand winding up (a dip before rising) and the
  opposite counts instead (docs/DIFFICULTIES.md, 2026-12-09).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Collection
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from yeddin.domain.features import MOTION_SECONDS, MOTION_STEPS, POSE_SIZE, motion_window, pose_vector, view_points
from yeddin.domain.geometry import HandFeatures
from yeddin.domain.gestures import NO_PINCH, Pose, PoseReading, is_front_pinch
from yeddin.domain.hand import NUM_LANDMARKS, FloatArray, Hand
from yeddin.domain.ports import GestureClassifier

NONE = "none"  # the motion model's "no swipe" class
OPPOSITE = {
    "swipe_left": "swipe_right",
    "swipe_right": "swipe_left",
    "swipe_up": "swipe_down",
    "swipe_down": "swipe_up",
}
#: Poses that arm the swipe gate: the index up, the other fingers not open. Swipes are made pointing, and a held point
#: drifts into the middle pinch's shape (the middle finger half open, the thumb near its tip) or, before up swipes, the
#: index pinch's: one participant's did within an hour, and the gate missed 40 of 67 swipes (docs/DIFFICULTIES.md,
#: round 10).
SWIPE_POSES = ("point", "pinch_middle", "pinch_index")
#: The swipe rule's defaults, chosen on round 12 (docs/DIFFICULTIES.md, 2026-12-08): at 0.9 with no opposite rule,
#: slow sweeps of a pointing hand (probability 0.90-0.93) and the hand coming back counted as swipes. They were chosen
#: while looking at the test recordings, so they are checked on new test recordings recorded before evaluating them.
SWIPE_THRESHOLD = 0.95
OPPOSITE_MS = 2000.0
#: How long a swipe is held to see whether it was a wind-up, the candidate value (off by default until it is confirmed
#: on new test recordings). Chosen on the training recordings only: there, the real swipe after a wind-up was named
#: 240-257 ms after the wind-up counted, the hand coming back after a swipe 372 ms or more (docs/DIFFICULTIES.md,
#: 2026-12-09).
SETTLE_MS = 300.0
_STROKE_MS = 600  # how far back a stroke is measured, for settle_ms
# a swipe direction's axis in view coordinates (x to the user's right as seen in the preview, y down) and its sign
DIRECTION = {"swipe_left": (0, -1.0), "swipe_right": (0, 1.0), "swipe_up": (1, -1.0), "swipe_down": (1, 1.0)}
_MISSING = np.full((NUM_LANDMARKS, 3), np.nan, np.float32)
KNUCKLES = [5, 9, 13, 17]  # the knuckle centre: where the hand is, whatever the fingers do
_HISTORY_MARGIN_MS = 300  # frames kept beyond the window, for interpolating at its start


def _check(model: GestureClassifier, shape: tuple[int, ...], what: str) -> None:
    if tuple(model.input_shape) != shape:
        raise ValueError(f"the {what} model takes inputs of shape {model.input_shape}, Yeddin gives {shape}")


@dataclass(frozen=True, slots=True)
class Recognition:
    label: str
    confidence: float
    #: swipes: when the movement was named, earlier than when it is returned if it waited for what follows it
    seen_ms: int | None = None


class PoseRecognizer:
    """Names one hand's pose."""

    def __init__(self, model: GestureClassifier, *, mirrored: bool) -> None:
        _check(model, (POSE_SIZE,), "pose")
        self._model = model
        self._mirrored = mirrored

    @property
    def classes(self) -> tuple[str, ...]:
        return self._model.classes

    def probabilities(self, hand: Hand) -> FloatArray:
        """One probability per class, in the order of ``classes``."""
        x = pose_vector(hand.landmarks, hand.aspect, hand.handedness, mirrored=self._mirrored)
        return np.asarray(self._model.predict(x[None])[0], np.float32)

    def recognize(self, hand: Hand) -> Recognition:
        probs = self.probabilities(hand)
        best = int(probs.argmax())
        return Recognition(self._model.classes[best], float(probs[best]))

    def recognize_all(self, hands: list[Hand]) -> list[Recognition]:
        """Several hands at once (faster than one by one)."""
        if not hands:
            return []
        x = np.stack([pose_vector(h.landmarks, h.aspect, h.handedness, mirrored=self._mirrored) for h in hands])
        probs = self._model.predict(x)
        best = probs.argmax(axis=1)
        return [Recognition(self._model.classes[b], float(p[b])) for b, p in zip(best, probs, strict=True)]


class ModelPoseClassifier:
    """The pose model behind the ``PoseClassifier`` port: the pose it names (``Pose.NONE`` for a class the app doesn't
    know) and the probability of each pose. Two things the fingertips know better: an index pinch with the tips apart
    is a pointing finger, and what looks like a fist can be an index pinch seen from the front."""

    def __init__(self, recognizer: PoseRecognizer) -> None:
        self._recognizer = recognizer
        known = {p.value for p in Pose}
        self._poses = [Pose(c) if c in known else Pose.NONE for c in recognizer.classes]

    def read(self, hand: Hand, features: HandFeatures) -> PoseReading:
        chances = dict.fromkeys(self._poses, 0.0)
        for pose, chance in zip(self._poses, self._recognizer.probabilities(hand).tolist(), strict=True):
            chances[pose] += chance
        if is_front_pinch(features):
            chances[Pose.PINCH_INDEX] = chances.get(Pose.PINCH_INDEX, 0.0) + chances.get(Pose.FIST, 0.0)
            chances[Pose.FIST] = 0.0
        pose = max(chances, key=chances.__getitem__)
        if pose is Pose.PINCH_INDEX and features.touch_index > NO_PINCH:
            pose = Pose.POINT
        return PoseReading(pose, chances)


class PoseGate:
    """Did the hand hold one of ``poses`` just before now? Feed it every frame; ``held(t_ms)`` is True when, within
    ``lookback_ms`` before ``t_ms``, some span of ``hold_ms`` (at least 80% of it covered by frames with a hand) had
    the pose model name one of ``poses``, at ``confidence`` or more, in at least ``share`` of those frames.

    With ``still``, the hand must also have been still in that span: its knuckle centre inside a box of ``still``
    (image fraction, both axes). With ``keep_ms``, the gate stays open that long after each swipe that counted
    (``swiped``), so swipes in a row, the hand coming back between them, count without holding still each time.

    The pose is checked before the swipe, not during it: the pose model reads moving hands badly (0.6% of the frames
    of open-hand swipes were named open palm), and a held, still pointing hand was named point in 100% of them.
    """

    def __init__(
        self,
        recognizer: PoseRecognizer,
        poses: Collection[str] = SWIPE_POSES,
        *,
        lookback_ms: float = 1500.0,
        hold_ms: float = 300.0,
        share: float = 0.8,
        confidence: float = 0.0,
        still: float | None = None,
        keep_ms: float = 0.0,
    ) -> None:
        if isinstance(poses, str) or not poses:
            raise ValueError("poses must be a collection of pose names, not empty")
        if lookback_ms <= 0 or hold_ms <= 0 or not 0 < share <= 1 or not 0 <= confidence <= 1:
            raise ValueError("lookback_ms and hold_ms > 0, share in (0, 1], confidence in [0, 1]")
        if (still is not None and still <= 0) or keep_ms < 0:
            raise ValueError("still > 0 (or None), keep_ms >= 0")
        self._recognizer = recognizer
        self.poses = frozenset(poses)
        self._lookback_ms = lookback_ms
        self._hold_ms = hold_ms
        self._share = share
        self._confidence = confidence
        self._still = still
        self._keep_ms = keep_ms
        self._last_swipe_ms = -np.inf
        # (time, named one of the poses, knuckle centre x, y), frames with a hand only
        self._frames: deque[tuple[int, bool, float, float]] = deque()

    def reset(self) -> None:
        self._frames.clear()
        self._last_swipe_ms = -np.inf

    def update(self, t_ms: int, hand: Hand | None) -> None:
        if hand is not None:
            r = self._recognizer.recognize(hand)
            x, y = hand.landmarks[KNUCKLES, :2].mean(axis=0)
            self._frames.append((t_ms, r.label in self.poses and r.confidence >= self._confidence, float(x), float(y)))
        while self._frames and t_ms - self._frames[0][0] > self._lookback_ms:
            self._frames.popleft()

    def swiped(self, t_ms: int) -> None:
        """A swipe counted at ``t_ms``: with ``keep_ms``, the gate stays open after it."""
        self._last_swipe_ms = t_ms

    def held(self, t_ms: int) -> bool:
        if t_ms - self._last_swipe_ms <= self._keep_ms:
            return True
        frames = [f for f in self._frames if t_ms - self._lookback_ms <= f[0] <= t_ms]
        first = 0
        named = 0  # frames named the pose in frames[first : last + 1], a span of at most hold_ms
        for last, (t, ok, _, _) in enumerate(frames):
            named += ok
            while t - frames[first][0] > self._hold_ms:
                named -= frames[first][1]
                first += 1
            n = last - first + 1
            if (
                t - frames[first][0] >= 0.8 * self._hold_ms
                and named >= self._share * n
                and self._is_still(frames[first : last + 1])
            ):
                return True
        return False

    def _is_still(self, span: list[tuple[int, bool, float, float]]) -> bool:
        if self._still is None:
            return True
        xy = np.array([(x, y) for _, _, x, y in span])
        return bool((xy.max(axis=0) - xy.min(axis=0)).max() < self._still)


class MotionStream:
    """The last moments of the hand's movement, and what the motion model makes of them."""

    def __init__(self, model: GestureClassifier, *, mirrored: bool) -> None:
        _check(model, (MOTION_STEPS, POSE_SIZE), "motion")
        if NONE not in model.classes:
            raise ValueError(f"the motion model has no {NONE!r} class")
        self._model = model
        self._mirrored = mirrored
        self._frames: deque[tuple[int, FloatArray]] = deque()
        self.aspect = 1.0

    @property
    def classes(self) -> tuple[str, ...]:
        return self._model.classes

    def reset(self) -> None:
        self._frames.clear()

    def push(self, t_ms: int, hand: Hand | None) -> FloatArray | None:
        """The frame at ``t_ms`` (increasing); returns one probability per class, or None when the hand was missing
        for too much of the window."""
        if self._frames and t_ms <= self._frames[-1][0]:
            raise ValueError("frame times must increase")
        if hand is not None:
            self.aspect = hand.aspect
        self._frames.append((t_ms, hand.landmarks if hand is not None else _MISSING))
        while t_ms - self._frames[0][0] > MOTION_SECONDS * 1000 + _HISTORY_MARGIN_MS:
            self._frames.popleft()
        window = motion_window(self.times, self.points, float(t_ms), self.aspect, mirrored=self._mirrored)
        return None if window is None else np.asarray(self._model.predict(window[None])[0], np.float32)

    @property
    def times(self) -> npt.NDArray[np.int64]:
        return np.fromiter((t for t, _ in self._frames), np.int64, len(self._frames))

    @property
    def points(self) -> FloatArray:
        """(frames, 21, 3) image landmarks, NaN where no hand was found."""
        return np.stack([p for _, p in self._frames])

    def view(self) -> FloatArray:
        """The same as the user sees them, in image heights."""
        return view_points(self.points, self.aspect, mirrored=self._mirrored)


class SwipeDetector:
    """Feed it every frame; it returns a swipe when one has just been made.

    The team's first rule, kept to compare against. The app uses ``yeddin.application.swipes``."""

    def __init__(
        self,
        model: GestureClassifier,
        *,
        mirrored: bool,
        threshold: float = SWIPE_THRESHOLD,
        cooldown_ms: float = 800.0,
        opposite_ms: float = OPPOSITE_MS,
        gate: PoseGate | None = None,
        settle_ms: float = 0.0,
    ) -> None:
        self._stream = MotionStream(model, mirrored=mirrored)
        if not 0 < threshold <= 1 or cooldown_ms < 0 or opposite_ms < 0 or settle_ms < 0:
            raise ValueError("threshold must be in (0, 1], cooldown_ms, opposite_ms and settle_ms >= 0")
        self._model = model
        self._threshold = threshold
        self._cooldown_ms = cooldown_ms
        self._opposite_ms = opposite_ms
        self._gate = gate
        self._settle_ms = settle_ms
        self._held: tuple[Recognition, int] | None = None  # a swipe waiting settle_ms, and when it was seen
        self._last_swipe_ms = -np.inf
        self._last_label = ""
        self._armed = True

    def reset(self) -> None:
        self._stream.reset()
        if self._gate is not None:
            self._gate.reset()
        self._last_swipe_ms = -np.inf
        self._last_label = ""
        self._armed = True
        self._held = None

    def update(self, t_ms: int, hand: Hand | None) -> Recognition | None:
        """The frame at ``t_ms`` (increasing) with the tracked hand, or None when no hand was found."""
        probs = self._stream.push(t_ms, hand)
        if self._gate is not None:
            self._gate.update(t_ms, hand)
        if self._held is not None:
            return self._settle(t_ms, probs)
        swipe = None if probs is None else self._candidate(t_ms, probs)
        if swipe is None:
            return None
        if self._settle_ms > 0:
            self._held = (swipe, t_ms)
            return None
        return self._count(swipe, t_ms)

    def _candidate(self, t_ms: int, probs: FloatArray) -> Recognition | None:
        """The swipe the model names now, if the rule lets it count."""
        best = int(probs.argmax())
        label = self._model.classes[best]
        if label == NONE:
            self._armed = True
            return None
        since = t_ms - self._last_swipe_ms
        if not self._armed or probs[best] < self._threshold or since < self._cooldown_ms:
            return None
        self._armed = False  # this movement is used up, whether it counts or not
        if label == OPPOSITE.get(self._last_label) and since < self._opposite_ms:
            return None  # the hand coming back after the last swipe
        if self._gate is not None and not self._gate.held(t_ms):
            return None  # a swipe-like movement made without holding a swipe pose first
        return Recognition(label, float(probs[best]), t_ms)

    def _count(self, swipe: Recognition, seen_ms: int) -> Recognition:
        self._last_swipe_ms = seen_ms  # the timers run from the movement, not from when it was returned
        self._last_label = swipe.label
        if self._gate is not None:
            self._gate.swiped(seen_ms)
        return swipe

    def _settle(self, t_ms: int, probs: FloatArray | None) -> Recognition | None:
        """A swipe is held: count the opposite instead if it comes with a bigger stroke, else the held one once
        ``settle_ms`` is up."""
        if self._held is None:
            return None
        held, seen_ms = self._held
        if probs is not None:
            if self._model.classes[int(probs.argmax())] == NONE:
                self._armed = True
            opposite = OPPOSITE[held.label]
            p = float(probs[self._model.classes.index(opposite)])
            if p >= self._threshold and self._stroke(opposite, t_ms - _STROKE_MS, whole=False) >= self._stroke(
                held.label, seen_ms - _STROKE_MS, whole=True
            ):
                self._held = None
                self._armed = False
                return self._count(Recognition(opposite, p, t_ms), t_ms)
        if t_ms - seen_ms > self._settle_ms:
            self._held = None
            return self._count(held, seen_ms)
        return None

    def _stroke(self, label: str, since_ms: float, *, whole: bool) -> float:
        """Along ``label``'s direction, over the frames since ``since_ms``: the whole stroke (from its start to its far
        end), or the stroke so far (from its start to now). In view units: only compared with another stroke."""
        view = self._stream.view()
        keep = (self._stream.times >= since_ms) & ~np.isnan(view[:, 0, 0])
        if not keep.any():
            return 0.0
        axis, sign = DIRECTION[label]
        view = view[keep]
        v = sign * view[:, KNUCKLES, axis].mean(axis=1)
        end = int(v.argmax()) if whole else len(v) - 1
        return float(v[end] - v[: end + 1].min())
