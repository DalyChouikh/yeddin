"""Composition root: the only place that wires concrete adapters to the application layer."""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from yeddin.application.detail import LARGE, Detail
from yeddin.application.engine import TrackingEngine
from yeddin.application.framing import Framing, Still
from yeddin.application.gesture_control import GestureController
from yeddin.application.gesture_recognition import ModelPoseClassifier, PoseGate, PoseRecognizer, SwipeDetector
from yeddin.application.session import Session
from yeddin.application.swipes import StrokeSwipeDetector
from yeddin.application.voice_typing import Voice, VoiceTyping
from yeddin.core.paths import models_dir
from yeddin.core.session import on_wayland
from yeddin.core.settings import Settings
from yeddin.domain.ports import (
    HandTracker,
    KeyOutput,
    PointerOutput,
    TextFields,
    TextOutput,
    Transcriber,
    WindowInFront,
    WindowLayers,
)
from yeddin.infrastructure.bundled_models import (
    MOTION_MODEL,
    POSE_MODEL,
    load_bundled,
    load_face_finder,
    load_speech_detector,
    load_touch,
)
from yeddin.infrastructure.model_store import (
    ARABIC,
    ENGLISH,
    FRENCH,
    HAND_LANDMARKER,
    ModelAsset,
    ModelStoreError,
    ProgressCallback,
    ensure_model,
    intact,
    look_for_room,
)


def build_tracker(settings: Settings, progress: ProgressCallback | None = None) -> HandTracker:
    """The hand tracker. Its model comes with the packaged app; from source it is downloaded on first use."""
    from yeddin.infrastructure.mediapipe_tracker import MediaPipeHandTracker

    shipped = Path(__file__).parent / "models"
    folder = shipped if (shipped / HAND_LANDMARKER.filename).is_file() else models_dir()
    model_path = ensure_model(HAND_LANDMARKER, folder, progress)
    return MediaPipeHandTracker(model_path, settings.tracking, mirrored=settings.camera.mirror, touch=load_touch())


def build_engine(settings: Settings, progress: ProgressCallback | None = None) -> TrackingEngine:
    """Create a ready-to-start engine.

    Heavy imports (OpenCV, MediaPipe) happen here, not at module import, so the GUI can appear instantly.
    """
    from yeddin.infrastructure.camera import OpenCVCamera

    tracker = build_tracker(settings, progress)
    camera, hand = settings.camera, settings.control.dominant_hand
    if camera.auto_zoom:
        usual, large = (camera.width, camera.height), camera.far_aspect > 0 and camera.width < LARGE[0]
        source = OpenCVCamera(replace(camera, width=LARGE[0], height=LARGE[1]) if large else camera)
        framing = Framing(load_face_finder(), mirrored=camera.mirror, aspect=camera.far_aspect if large else 0.0)
        detail = Detail(source, usual, large=large)
        return TrackingEngine(source, tracker, mirror=camera.mirror, framing=framing, detail=detail, mouse_hand=hand)
    if camera.zoom > 1.0:
        camera = replace(camera, width=max(camera.width, LARGE[0]), height=max(camera.height, LARGE[1]))
    still = Still(camera.zoom)
    return TrackingEngine(OpenCVCamera(camera), tracker, mirror=camera.mirror, framing=still, mouse_hand=hand)


def _system_pointer() -> PointerOutput:
    if sys.platform == "win32":
        from yeddin.infrastructure.win_input import SendInputPointer

        return SendInputPointer()
    if sys.platform == "darwin":
        from yeddin.infrastructure.mac import QuartzPointer

        return QuartzPointer()
    from yeddin.infrastructure.x11 import Connection, XTestPointer

    if not on_wayland():
        return XTestPointer()
    from yeddin.infrastructure.uinput import UInputPointer

    # Wayland tells nobody where the displays and the cursor are, but its X server for older programs does.
    connection = Connection()
    try:
        return UInputPointer(connection.display_under_cursor())
    finally:
        connection.close()


def build_pointer() -> PointerOutput:
    """The mouse of this system. Raises ``ControlNotAllowedError`` where the user has to permit it first."""
    from yeddin.infrastructure.smooth_pointer import SmoothPointer

    return SmoothPointer(_system_pointer())


def build_keys() -> KeyOutput:
    if sys.platform == "win32":
        from yeddin.infrastructure.win_input import SendInputKeys

        return SendInputKeys()
    if sys.platform == "darwin":
        from yeddin.infrastructure.mac import QuartzKeys

        return QuartzKeys()
    if on_wayland():
        from yeddin.infrastructure.uinput import UInputKeys

        return UInputKeys()
    from yeddin.infrastructure.x11 import XTestKeys

    return XTestKeys()


def build_text() -> TextOutput:
    """What the on-screen keyboard types with."""
    if sys.platform == "win32":
        from yeddin.infrastructure.win_input import SendInputText

        return SendInputText()
    if sys.platform == "darwin":
        from yeddin.infrastructure.mac import QuartzText

        return QuartzText()
    if on_wayland():
        from yeddin.infrastructure.uinput import UInputText

        return UInputText()
    from yeddin.infrastructure.x11 import XTestText

    return XTestText()


def build_fields() -> TextFields:
    """What notices text fields. Raises OSError where the system has no such service."""
    if sys.platform == "win32":
        from yeddin.infrastructure.win_fields import AutomationFields

        return AutomationFields()
    if sys.platform == "darwin":
        from yeddin.infrastructure.mac_fields import AccessibilityFields

        return AccessibilityFields()
    from yeddin.infrastructure.linux_fields import AtSpiFields

    return AtSpiFields()


def build_front() -> WindowInFront:
    """What tells which window is in front. Raises OSError where nothing does."""
    if sys.platform == "win32":
        from yeddin.infrastructure.win_front import Win32Front

        return Win32Front()
    if sys.platform == "darwin":
        from yeddin.infrastructure.mac_front import MacFront

        return MacFront()
    from yeddin.infrastructure.x11_front import X11Front

    return X11Front()


def build_layers(window: int) -> WindowLayers | None:
    """What keeps the window with this number in sight. None where being above all others is enough."""
    if sys.platform == "win32":
        from yeddin.infrastructure.win_layers import Layers

        return Layers(window)
    return None


@dataclass(frozen=True)
class SpeechModel:
    file: ModelAsset
    build: Callable[[Path], Transcriber]

    @property
    def megabytes(self) -> int:
        return round(self.file.size / 1e6)

    def is_there(self) -> bool:
        return self._path.is_file()

    def download(self, progress: ProgressCallback) -> None:
        """May take minutes."""
        look_for_room(self.file, models_dir())
        ensure_model(self.file, models_dir(), progress)

    def load(self) -> Transcriber:
        if not intact(self.file, models_dir()):
            raise ModelStoreError("The speech model is damaged")
        return self.build(self._path)

    def remove(self) -> None:
        self._path.unlink(missing_ok=True)

    @property
    def _path(self) -> Path:
        return models_dir() / self.file.filename


def build_speech() -> dict[str, SpeechModel]:
    """The model for each language of voice typing. For Arabic it is told to expect Tunisian: that was never worse with
    standard Arabic, and understood a little more of the rest (docs/DIFFICULTIES.md, 2026-12-30)."""

    def model(file: ModelAsset, language: str) -> SpeechModel:
        def build(pack: Path) -> Transcriber:
            from yeddin.infrastructure.tinyasr import TinyAsrTranscriber

            return TinyAsrTranscriber(pack, language)

        return SpeechModel(file, build)

    return {"en": model(ENGLISH, "en"), "fr": model(FRENCH, "fr"), "ar": model(ARABIC, "ar-TN")}


def build_voice(
    speech: Mapping[str, SpeechModel],
    *,
    changed: Callable[[Voice, str], None],
    wrote: Callable[[str], None],
    loudness: Callable[[float], None],
) -> VoiceTyping:
    from yeddin.infrastructure.microphone import SystemMicrophone

    loads = {language: model.load for language, model in speech.items()}
    detector = load_speech_detector()
    return VoiceTyping(SystemMicrophone(), detector, loads, changed=changed, wrote=wrote, loudness=loudness)


def build_controller(
    settings: Settings, pointer: PointerOutput | None = None, keys: KeyOutput | None = None
) -> GestureController:
    """The trained models (shipped in the package) behind the gesture controller, driving this system's mouse and keys
    unless others are given. ``control.swipe_rule`` chooses between the swipe rule that also looks at the movement and
    the first one, the model at 0.95 alone."""
    mirrored = settings.camera.mirror
    poses = PoseRecognizer(load_bundled(POSE_MODEL), mirrored=mirrored)
    motion = load_bundled(MOTION_MODEL)
    rule = StrokeSwipeDetector if settings.control.swipe_rule == "stroke" else SwipeDetector
    swipes = rule(motion, mirrored=mirrored, gate=PoseGate(poses))
    return GestureController(
        settings.control,
        pointer or build_pointer(),
        keys or build_keys(),
        ModelPoseClassifier(poses),
        swipes,
        mirrored=mirrored,
    )


def build_session(
    settings: Settings,
    progress: ProgressCallback | None = None,
    pointer: PointerOutput | None = None,
    keys: KeyOutput | None = None,
) -> Session:
    # first: it says at once if the system doesn't let Yeddin move the mouse
    controller = build_controller(settings, pointer, keys)
    return Session(build_engine(settings, progress), controller)
