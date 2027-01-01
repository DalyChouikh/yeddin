"""Interfaces (ports) the application depends on. Concrete adapters live in ``yeddin.infrastructure``.

Depending on these protocols, not on OpenCV or MediaPipe directly, keeps the pipeline testable with fakes and
lets an adapter be swapped (another camera API, another hand model) without touching the rest of the code.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import numpy as np
import numpy.typing as npt

from yeddin.domain.geometry import HandFeatures
from yeddin.domain.gestures import PoseReading
from yeddin.domain.hand import FloatArray, Hand, Handedness

ImageArray = npt.NDArray[np.uint8]
Samples = npt.NDArray[np.float32]  # sound, one channel, from -1 to 1
RATE = 16_000  # samples a second: what speech models listen to


class FrameSourceError(RuntimeError):
    """The frame source could not be opened or stopped delivering frames."""


class FrameSource(Protocol):
    """Gives video frames as (H, W, 3) uint8 **BGR** arrays."""

    def open(self) -> None: ...

    def read(self) -> ImageArray | None:
        """Next frame, or ``None`` if the device produced nothing this time."""
        ...

    def close(self) -> None: ...

    @property
    def description(self) -> str: ...

    @property
    def rate(self) -> float:
        """The pictures a second it offers; 0 when it doesn't say."""
        ...

    def resize(self, width: int, height: int) -> None:
        """Give pictures of about this size from now on. It may take a moment, and give another size instead. Raises
        FrameSourceError if none come any more."""
        ...


@dataclass(frozen=True, slots=True)
class Face:
    """Where somebody's face is, in fractions of the picture's width and height. Not whose it is."""

    left: float
    top: float
    width: float
    height: float


class FaceFinder(Protocol):
    """Finds the faces in an (H, W, 3) uint8 **BGR** picture."""

    def find(self, bgr: ImageArray, *, closely: bool) -> tuple[Face, ...]:
        """``closely`` takes three times as long, and finds people far away too."""
        ...


class TouchReader(Protocol):
    """Sees in the picture whether the tips of a hand's thumb and index touch."""

    def read(self, rgb: ImageArray, landmarks: FloatArray, *, flipped: bool) -> float:
        """How surely they do, 0 to 1. ``flipped``: the hand looks like a left one does in a mirror."""
        ...


class HandTracker(Protocol):
    """Finds hands in an (H, W, 3) uint8 **RGB** image. Timestamps must increase strictly."""

    def detect(self, rgb: ImageArray, timestamp_ms: int, wanted: Handedness, *, both: bool = False) -> tuple[Hand, ...]:
        """``wanted`` is the hand that matters. Others may be among those found, or be all there is; with ``both``, the
        user's other hand is looked for as well."""
        ...

    def close(self) -> None: ...


class PoseClassifier(Protocol):
    """Names the static hand pose in one frame."""

    def read(self, hand: Hand, features: HandFeatures) -> PoseReading: ...


class GestureClassifier(Protocol):
    """A trained gesture model: one probability per class for each input (``yeddin.infrastructure.gesture_model``)."""

    @property
    def classes(self) -> tuple[str, ...]: ...

    @property
    def input_shape(self) -> tuple[int, ...]: ...

    def predict(self, x: FloatArray) -> FloatArray:
        """(N, *input_shape) -> (N, len(classes)) probabilities."""
        ...


class MouseButton(StrEnum):
    LEFT = "left"
    RIGHT = "right"


class ControlNotAllowedError(RuntimeError):
    """The system won't let Yeddin move the mouse until the user says so. The text says what is missing. ``ask``
    asks for it, may take as long as the user does, and returns whether it is granted now. Where the answer is given
    somewhere else, ``then`` says what is left to do there, and ``granted`` whether it has been done."""

    def __init__(
        self,
        message: str,
        ask: Callable[[], bool] | None = None,
        then: str = "",
        granted: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__(message)
        self.ask, self.then, self.granted = ask, then, granted


class PointerOutput(Protocol):
    """Drives the system mouse. Coordinates are normalised to [0, 1] across the display the hand controls."""

    @property
    def aspect(self) -> float:
        """Width / height of that display."""
        ...

    def move_to(self, x: float, y: float, velocity: tuple[float, float] = (0.0, 0.0)) -> None:
        """Go to (x, y). ``velocity`` (per second, same units) says how the position is changing, for an output that
        keeps the cursor moving between two camera frames."""
        ...

    def press(self, button: MouseButton) -> None: ...

    def release(self, button: MouseButton) -> None: ...

    def scroll(self, units: int) -> None:
        """Turn the wheel where the cursor is: 120 units is one notch, positive scrolls up (away from the user)."""
        ...

    def zoom(self, units: int) -> None:
        """Zoom where the cursor is, in if positive: 120 units is as much as one notch of the wheel with Ctrl held."""
        ...

    def end_zoom(self) -> None:
        """No more of it comes for now. To be called once after ``zoom``, or a key may stay pressed."""
        ...

    def close(self) -> None:
        """Tracking stopped: nothing more will be sent."""
        ...


class SystemKey(StrEnum):
    VOLUME_UP = "volume_up"
    VOLUME_DOWN = "volume_down"
    MUTE = "mute"  # the sound, off or on again
    PLAY_PAUSE = "play_pause"
    NEXT_TRACK = "next_track"
    PREVIOUS_TRACK = "previous_track"
    NEXT_PAGE = "next_page"
    PREVIOUS_PAGE = "previous_page"
    FORWARD = "forward"  # the arrow keys: a few seconds on or back in most players
    BACK = "back"


class KeyOutput(Protocol):
    """Presses keys: media and volume keys act on the whole system, page keys on the window in front."""

    def tap(self, key: SystemKey) -> None: ...


class EditKey(StrEnum):
    BACKSPACE = "backspace"
    ENTER = "enter"
    LEFT = "left"
    RIGHT = "right"


class NotInLayoutError(RuntimeError):
    """The computer's own keyboard layout lacks a character, and nothing else can type it. The others were typed."""


class TextOutput(Protocol):
    """Writes into whatever has the keyboard, as if typed there."""

    def type(self, text: str) -> None:
        """Raises NotInLayoutError."""
        ...

    def tap(self, key: EditKey) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class TextField:
    """Where a text field is on the desktop, in the system's own coordinates. Empty if it doesn't say."""

    left: int = 0
    top: int = 0
    right: int = 0
    bottom: int = 0

    def __bool__(self) -> bool:
        return self.right > self.left and self.bottom > self.top

    def holds(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


class MicrophoneError(RuntimeError):
    """There is no microphone, or the system doesn't let Yeddin hear it."""


class Microphone(Protocol):
    """Hears what is said, ``RATE`` samples a second."""

    def start(self, heard: Callable[[Samples], None]) -> None:
        """Gives each piece to ``heard`` as it comes, on a thread of its own. Raises MicrophoneError."""
        ...

    def stop(self) -> None:
        """Afterwards ``heard`` isn't called any more, and the system shows that nobody listens."""
        ...


class SpeechDetector(Protocol):
    """Tells speech from everything else. It listens to one piece after the other and remembers what came before."""

    @property
    def piece(self) -> int:
        """How many samples a piece has."""
        ...

    def reset(self) -> None:
        """What comes now has nothing to do with what came before."""
        ...

    def read(self, piece: Samples) -> float:
        """How surely somebody speaks, 0 to 1."""
        ...


class Transcriber(Protocol):
    """Turns speech in one language into text."""

    def read(self, speech: Samples) -> str:
        """What is said in a phrase of up to half a minute. It ends in "..." if the sentence doesn't end there."""
        ...

    def close(self) -> None: ...


class WindowLayers(Protocol):
    """Keeps one of Yeddin's windows in sight while another program is in front."""

    def keep_in_sight(self) -> None:
        """To be called now and then while the window is there."""
        ...

    def give_back(self) -> None:
        """The window has gone: undo what was done to the windows of others."""
        ...


@dataclass(frozen=True, slots=True)
class FrontWindow:
    """The window that the keyboard goes to."""

    program: str  # the file that runs on Windows and Linux, the app's name on a Mac
    title: str
    full_screen: bool
    kind: str = ""  # what Windows calls its class
    framed: bool = False  # known to have a title bar or a button that closes it


class WindowInFront(Protocol):
    @property
    def see_through(self) -> bool:
        """Whether windows can be transparent here: a desktop without that shows them black."""
        ...

    def look(self) -> FrontWindow | None:
        """None while there is none, or none that can be known."""
        ...

    def close(self) -> None: ...


class TextFields(Protocol):
    """Knows whether the keyboard is in a text field. Use it from the thread that made it: the app that is asked may
    take its time."""

    def cursor(self) -> tuple[int, int]:
        """Where the mouse is, in the coordinates of ``TextField``."""
        ...

    def prepare(self) -> None:
        """To be called now and then. Browsers tell of their fields only a while after somebody has asked for the first
        time, so the app in front is asked something before there is a click."""
        ...

    def focused(self) -> TextField | None:
        """The text field that has the keyboard, or None if something else has it."""
        ...

    def close(self) -> None: ...
