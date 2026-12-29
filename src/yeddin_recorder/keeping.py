"""The file that the recorder leaves behind: a .zip with

- ``recording.npz``: the hand that Yeddin follows, in the format of all recordings (yeddin.infrastructure.recordings);
- ``more.npz``: what that format has no place for;
- ``about.txt``: what is in the file, for the one who sends it.

No picture ever gets here: ``add`` takes the points out of each frame and forgets the frame.
"""

from __future__ import annotations

import io
import tempfile
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from yeddin.application.engine import FrameResult
from yeddin.domain.hand import NUM_LANDMARKS, FloatArray, Hand, Handedness
from yeddin.infrastructure.recordings import Recording, RecordingWriter, Segment


class Notebook:
    def __init__(self, segments: Sequence[Segment], wanted: Handedness) -> None:
        self._writer = RecordingWriter(segments, wanted)
        self._size = (0, 0)
        self._touch: list[float] = []
        self._searched: list[bool] = []
        self._dark: list[bool] = []
        self._looks: list[tuple[int, Hand]] = []

    def add(self, frame: FrameResult, segment: int, second: Hand | None = None) -> None:
        """``second``: what the second look found in this picture (see second_look.py)."""
        height, width = frame.frame_rgb.shape[:2]
        self._size = (width, height)
        hand = self._writer.add(frame.tracking, segment)
        self._touch.append(float("nan") if hand is None or hand.touch is None else hand.touch)
        self._searched.append(bool(frame.tracking.hands) or frame.tracking.inference_ms > 0)
        self._dark.append(frame.needs_light)
        if second is not None:
            self._looks.append((self._writer.frames - 1, second))

    def discard(self, segments: Sequence[int]) -> None:
        """What was recorded of them so far is no good: the camera failed, and they are asked for again."""
        for segment in segments:
            self._writer.discard_segment(segment)

    def save(self, folder: Path, name: str, meta: Mapping[str, Any], about: str) -> Path:
        """Writes ``name`` or replaces it: there is always one whole file, or none."""
        path = folder / name
        with tempfile.TemporaryDirectory() as scratch:
            recording = Path(scratch) / "recording.npz"
            self._writer.save(recording, {**meta, "frame_size": self._size})
            content = recording.read_bytes()
        part = path.with_name(f"{path.name}.part")
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as made:  # both are compressed already
                made.writestr("recording.npz", content)
                made.writestr("more.npz", self._more())
                made.writestr("about.txt", about.encode("utf-8-sig"))  # with the mark by which Notepad knows it
            part.replace(path)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        return path

    def _more(self) -> bytes:
        empty = np.empty((0, NUM_LANDMARKS, 3), np.float32)
        file = io.BytesIO()
        np.savez_compressed(
            file,
            touch=np.asarray(self._touch, np.float32),
            searched=np.asarray(self._searched, bool),
            dark=np.asarray(self._dark, bool),
            look_at=np.asarray([at for at, _ in self._looks], np.int32),
            look_hand=np.asarray([str(hand.handedness) for _, hand in self._looks], "<U5"),
            look_score=np.asarray([hand.score for _, hand in self._looks], np.float32),
            look_image=np.stack([hand.landmarks for _, hand in self._looks]) if self._looks else empty,
            look_world=np.stack([hand.world for _, hand in self._looks]) if self._looks else empty,
        )
        return file.getvalue()


@dataclass(frozen=True)
class Received:
    """Such a file, read again."""

    recording: Recording
    touch: FloatArray  # per picture: how surely thumb and index touch, NaN without a hand
    searched: npt.NDArray[np.bool_]  # per picture: whether Yeddin looked for a hand in it
    dark: npt.NDArray[np.bool_]  # per picture: whether the room was too dark
    looks: dict[int, Hand]  # by the number of the picture
    about: str

    @classmethod
    def load(cls, path: Path) -> Received:
        with zipfile.ZipFile(path) as made, tempfile.TemporaryDirectory() as scratch:
            file = Path(scratch) / "recording.npz"
            file.write_bytes(made.read("recording.npz"))
            recording = Recording.load(file)
            with np.load(io.BytesIO(made.read("more.npz"))) as z:
                more = {name: z[name] for name in z.files}
            about = made.read("about.txt").decode("utf-8-sig")
        looks = {
            int(at): Hand(image, world, Handedness(str(hand)), float(score), recording.aspect)
            for at, image, world, hand, score in zip(
                more["look_at"], more["look_image"], more["look_world"], more["look_hand"], more["look_score"],
                strict=True,
            )
        }  # fmt: skip
        return cls(recording, more["touch"], more["searched"], more["dark"], looks, about)

    def hands(self) -> list[Hand | None]:
        """As Yeddin saw them, with the touch of the fingertips."""
        return [
            None if hand is None else replace(hand, touch=None if np.isnan(touch) else float(touch))
            for hand, touch in zip(self.recording.hands(), self.touch, strict=True)
        ]
