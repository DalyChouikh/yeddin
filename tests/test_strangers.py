"""Reading IPN Hand, on a made-up copy of its files."""

import json
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest
import strangers

from handmaker import POINT, make_hand
from yeddin.domain.features import MOTION_STEPS, POSE_SIZE
from yeddin.domain.hand import Handedness
from yeddin.infrastructure.bundled_models import MOTION_MODEL, load_bundled

NAME = "1CM1_4_R_#1"
FRAMES = 240


def _points(x: float) -> dict[str, list[float]]:
    points = make_hand(extended=POINT, image_xy=(x, 0.5)).landmarks
    return {str(i): [float(v) for v in p] for i, p in enumerate(points)}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """The hand goes left and right for 8 s, no hand in frame 5, a second hand far away in frame 10."""
    frames = {}
    for i in range(FRAMES):
        found = [{"landmarks": _points(0.4 + 0.15 * np.sin(i / 8)), "handedness": "Right"}]
        if i == 9:
            found.insert(0, {"landmarks": _points(0.95), "handedness": "Left"})
        frames[f"{NAME}_{i + 1:06d}.jpg"] = {"hand_landmarks": [] if i == 4 else found}
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr(f"landmarks_mp_hands/{NAME}.json", json.dumps(frames))
    with zipfile.ZipFile(tmp_path / "b.zip", "w") as z:
        z.writestr(f"temporal_annotations/{NAME}.txt", f"0,1, 30\r\n1,31, 200\r\n\r\n7,201,{FRAMES}\n")
    (tmp_path / "metadata.csv").write_text(f"Video Name,Frames,Hand\n{NAME},{FRAMES},Left\n", encoding="utf-8")
    return tmp_path


def test_a_video_is_read(folder: Path) -> None:
    video = strangers.load(folder, NAME)
    assert (video.person, video.side) == ("1CM1_4_R", Handedness.LEFT)
    assert np.flatnonzero(~video.seen).tolist() == [4]
    assert np.abs(np.diff(video.points[5:, 9, 0])).max() < 0.05, "the far hand was taken"
    assert [int((video.doing == k).sum()) for k in (0, 1, 7)] == [30, 170, 40]
    minutes, _ = strangers.swipes_nobody_made(video)
    assert minutes == pytest.approx(170 / 30 / 60)


def test_examples_of_none_never_hold_a_throw(folder: Path) -> None:
    video = strangers.load(folder, NAME)
    windows = strangers.none_windows(video)
    assert windows.shape[1:] == (MOTION_STEPS, POSE_SIZE)
    assert 100 < len(windows) <= 200 - 48
    model = load_bundled(MOTION_MODEL)
    more = strangers.none_windows(video, model)
    fooled = 1 - model.predict(more.astype(np.float32))[:, 0] >= 0.1
    assert len(more) >= len(windows)
    assert len(more) - fooled.sum() <= len(windows), "one that neither was picked nor fools the model"
    video.doing[:] = 7
    assert len(strangers.none_windows(video, model)) == len(strangers.none_windows(video)) == 0


def test_nobody_is_in_both_halves() -> None:
    names = [f"P{p}_{v}" for p in range(50) for v in range(4)]
    train, test = strangers.split(names)
    people = [{n.rsplit("_", 1)[0] for n in part} for part in (train, test)]
    assert [len(p) for p in people] == [30, 20]
    assert not people[0] & people[1]
    assert strangers.split(names) == (train, test)


def test_a_hand_that_only_points_never_clicks(folder: Path) -> None:
    assert strangers.clicks_nobody_made(strangers.load(folder, NAME)) == (0, 0)


def test_the_pictures_are_looked_at_only_where_they_fit(folder: Path) -> None:
    video = strangers.load(folder, NAME)

    def film(frames: int) -> None:
        writer = cv2.VideoWriter(str(folder / f"{NAME}.avi"), cv2.VideoWriter.fourcc(*"MJPG"), 30, (160, 120))
        for _ in range(frames):
            writer.write(np.full((120, 160, 3), 90, np.uint8))
        writer.release()

    assert strangers.film(folder, video) is None, "there is no video"
    film(FRAMES - 4)
    assert strangers.film(folder, video) is None, "its pictures don't fit the points"
    film(FRAMES)
    opened = strangers.film(folder, video)
    assert opened is not None
    seen = strangers.looked_at(video, opened)
    assert seen.touch is not None
    assert (seen.touch.min(), seen.touch.max()) == (0.0, 0.0), "the thumb hangs far from the index"
    assert strangers.clicks_nobody_made(seen) == (0, 0)
