"""How well does pointing transfer to another person? An offline experiment on IPN HandS.

    python tools/pointing_report.py FOLDER > pointing.json

Use the same three files as tools/strangers.py. No pictures, mouse actions, model updates or stored profiles.
The report separates tracker coverage from raw pose agreement. IPN labels the activity, not fingertip contact.
The experiment borrows 60 tracked pointing frames from one clip per person. Only OTHER clips score the trial.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import strangers
from train_poses import _BY_MIDDLE, apart

from yeddin.application.gesture_recognition import SWIPE_POSES
from yeddin.domain.features import POSE_SIZE, pose_vector
from yeddin.domain.hand import FloatArray, Landmark
from yeddin.infrastructure.bundled_models import POSE_MODEL, load_bundled
from yeddin.infrastructure.gesture_model import GestureModel

_PRACTICE = 60
_TWO_FINGERS = 2  # IPN HandS P2F, pointing with two fingers


@dataclass(frozen=True)
class Example:
    centre: FloatArray
    radius: float

    @classmethod
    def learn(cls, pointing: FloatArray) -> Example:
        """A typical pointing hand, and how far the person usually moves from it in pose space."""
        if len(pointing) < _PRACTICE:
            raise ValueError("too few tracked pointing frames for the practice clip")
        sample = pointing[:_PRACTICE]
        centre = np.median(sample, axis=0)
        return cls(centre, float(np.quantile(np.linalg.norm(sample - centre, axis=1), 0.9)))

    def matches(self, x: FloatArray) -> np.ndarray:
        return np.linalg.norm(x - self.centre, axis=1) <= self.radius


@dataclass
class Counts:
    pointing: int = 0
    tracked: int = 0
    named_point: int = 0
    named_middle_pinch: int = 0
    named_any_swipe_pose: int = 0
    clear_of_middle: int = 0
    clear_named_point: int = 0
    trial_tracked: int = 0
    trial_named_point: int = 0
    trial_extra_points: int = 0
    trial_other_tracked: int = 0
    trial_changed_outside_pointing: int = 0
    trial_changed_on_two_fingers: int = 0

    def add(self, video: strangers.Video, x: FloatArray, names: np.ndarray, matches: np.ndarray | None) -> None:
        doing = video.doing[video.seen]
        pointing = doing == strangers.POINTING
        middle = names == "pinch_middle"
        raw = int((pointing & (names == "point")).sum())
        self.pointing += int((video.doing == strangers.POINTING).sum())
        self.tracked += int(pointing.sum())
        self.named_point += raw
        self.named_middle_pinch += int((pointing & middle).sum())
        self.named_any_swipe_pose += int(np.isin(names[pointing], SWIPE_POSES).sum())
        # train_poses selects pointing hands where thumb and middle tip appear apart in the image.
        clear = pointing & (apart(x, Landmark.THUMB_TIP, Landmark.MIDDLE_TIP) > _BY_MIDDLE)
        self.clear_of_middle += int(clear.sum())
        self.clear_named_point += int((clear & (names == "point")).sum())
        if matches is not None:
            changed = middle & matches
            self.trial_tracked += int(pointing.sum())
            self.trial_named_point += raw
            self.trial_extra_points += int((pointing & changed).sum())
            self.trial_other_tracked += int((~pointing).sum())
            self.trial_changed_outside_pointing += int((~pointing & changed).sum())
            self.trial_changed_on_two_fingers += int(((doing == _TWO_FINGERS) & changed).sum())


def measure(folder: Path, clips: list[str], model: GestureModel) -> Counts:
    """Use the first clip by filename for practice. Evaluate the raw model on all clips."""
    totals = Counts()
    example = None
    for name in sorted(clips):
        video = strangers.load(folder, name)
        if (video.doing < 0).any():
            raise ValueError(f"{name}: incomplete annotations")
        x = np.asarray(
            [pose_vector(p, strangers.ASPECT, video.side, mirrored=False) for p in video.points[video.seen]],
            np.float32,
        ).reshape(-1, POSE_SIZE)
        labels = np.array(model.classes)[model.predict(x).argmax(axis=1)] if len(x) else np.array([], dtype=str)
        totals.add(video, x, labels, example.matches(x) if example is not None else None)
        if example is None:
            example = Example.learn(x[video.doing[video.seen] == strangers.POINTING])
    return totals


def report(folder: Path) -> dict[str, object]:
    names = strangers.videos(folder)
    by_person: defaultdict[str, list[str]] = defaultdict(list)
    for name in names:
        by_person[strangers.person(name)].append(name)
    # split() shuffles the people it sees. Missing people would change who is in the test set.
    if len(by_person) != 50 or any(len(clips) != 4 for clips in by_person.values()):
        raise ValueError("expected all 50 IPN participants with four clips each")
    _, test = strangers.split(names)
    model = load_bundled(POSE_MODEL)
    people = sorted({strangers.person(name) for name in test})
    rows = [asdict(measure(folder, by_person[person], model)) for person in people]
    return {
        "model_sha256": POSE_MODEL.sha256,
        "minimum_thumb_middle_gap_exclusive": _BY_MIDDLE,
        "practice_tracked_frames": _PRACTICE,
        "totals": {key: sum(row[key] for row in rows) for key in rows[0]},
        "people": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.folder), indent=2))


if __name__ == "__main__":
    main()
