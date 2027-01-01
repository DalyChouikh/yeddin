"""Typed, validated application settings persisted as JSON.

Unknown keys are ignored and invalid values fall back to their defaults (with a warning), so a hand-edited or
outdated settings file can never stop the app from starting. The file holds only what differs from the defaults, so
a better default reaches everyone who never touched that setting.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from enum import Enum, StrEnum
from pathlib import Path
from typing import Any, get_type_hints

from yeddin.domain.hand import Handedness

log = logging.getLogger(__name__)


class CameraBackend(StrEnum):
    AUTO = "auto"
    DSHOW = "dshow"
    MSMF = "msmf"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True, slots=True)
class CameraSettings:
    index: int = 0
    width: int = 640
    height: int = 480
    fps: int = 30
    backend: CameraBackend = CameraBackend.AUTO
    mirror: bool = True
    #: Zoom in by itself on somebody far from the camera (yeddin.application.framing).
    auto_zoom: bool = True
    #: Without that: how much closer the middle of the image is brought. The tracker finds a hand only when it covers
    #: enough of the image. Above 1, the camera is asked for 1280x720, so the enlarged part keeps its detail.
    zoom: float = 1.0
    #: Not a choice: once Yeddin was used from far away, width by height of this camera's usual pictures. From then on
    #: it gives large ones (yeddin.application.detail), and the same part of them is used.
    far_aspect: float = 0.0

    def __post_init__(self) -> None:
        _require(1.0 <= self.zoom <= 4.0, "camera.zoom must be in [1, 4]")
        _require(self.index >= 0, "camera.index must be >= 0")
        _require(self.far_aspect == 0 or 0.3 <= self.far_aspect <= 4, "camera.far_aspect must be 0 or in [0.3, 4]")
        _require(self.width > 0 and self.height > 0, "camera resolution must be positive")
        _require(1 <= self.fps <= 240, "camera.fps must be in [1, 240]")


@dataclass(frozen=True, slots=True)
class TrackingSettings:
    min_detection_confidence: float = 0.6
    min_presence_confidence: float = 0.5
    min_tracking_confidence: float = 0.5

    def __post_init__(self) -> None:
        for name in ("min_detection_confidence", "min_presence_confidence", "min_tracking_confidence"):
            _require(0.0 <= getattr(self, name) <= 1.0, f"tracking.{name} must be in [0, 1]")


@dataclass(frozen=True, slots=True)
class ControlSettings:
    """Mouse control. Pinch values are thumb-to-fingertip distances in palm lengths, measured on the image.

    The region is the part of the camera image (fractions of width/height, mirrored view) that maps to the whole
    screen, for a right hand; it is mirrored for a left hand. Defaults come from a real recording
    (``tools/analyze_capture.py``): pinches measured 0.12-0.20 and normal use rarely went below 0.30; the knuckles
    stayed in x 0.48-0.91, y 0.30-0.49 while the user aimed at every part of the screen."""

    enabled_on_start: bool = True  # the last choice of the switch; an open hand is needed to begin either way
    dominant_hand: Handedness = Handedness.RIGHT
    hotkey: str = "Ctrl+Alt+G"
    wake_hold_s: float = 0.8
    sleep_after_s: float = 2.5
    mute_hold_s: float = 0.8  # a fist held still this long switches the sound off, or on again
    sleep_hold_s: float = 2.0  # an open palm kept up this long after it switched the mode puts Yeddin to sleep
    pinch_on: float = 0.20  # used alone only without a pose model; with one, see yeddin.application.pinch
    pinch_off: float = 0.32  # letting go takes pinch_off - pinch_on more than touching
    click_rollback_s: float = 0.2  # a click lands where the cursor was before the fingers started closing
    region_left: float = 0.45
    region_right: float = 0.90
    region_top: float = 0.28
    region_bottom: float = 0.60
    smoothing_min_cutoff: float = 0.8
    smoothing_beta: float = 12.0
    precision: float = 0.7  # a slow hand moves the cursor by this share of its movement; 1 turns precision off
    drag_start: float = 0.025  # a pinch that moves the hand less than this (screen heights) is a click, not a drag
    # Gestures (yeddin.application.gesture_control). First values, to be tuned in real use.
    hold_grace_s: float = 0.15  # a held pose survives other poses named this long (the model's odd wrong frame)
    # Open palm between mouse and swipe mode: held longer than to wake, and still. Chosen on the training recordings
    # (accidental switches 1.97 -> 0.25 per minute), 0.93 per minute on the test ones (docs/DIFFICULTIES.md).
    switch_hold_s: float = 1.2
    switch_max_speed: float = 0.5  # palm lengths per second (knuckle centre over the last 0.3 s)
    volume_hold_s: float = 0.3  # thumbs up/down held this long: first volume step
    volume_repeat_s: float = 0.25  # then one step every this long while held
    scroll_start_s: float = 0.2  # V sign held this long before its movement scrolls
    scroll_gain: float = 4000.0  # wheel units (120 per notch) per image height of hand movement, V sign
    swipe_rule: str = "stroke"  # "stroke": the movement counts too (yeddin.application.swipes); "model": the first rule
    #: What swipes are for. "videos": up and down turn the wheel by ``swipe_notches`` (many feeds ignore Page Down),
    #: left and right change track, a quick pinch plays or pauses. "slides": every swipe turns one page with Page Down
    #: or Page Up, what a presenter's clicker sends; the wheel's three notches can be three slides. "auto": slides while
    #: a presentation is running (``yeddin.application.presentation``), videos otherwise.
    swipes_for: str = "auto"
    swipe_notches: int = 3
    natural_scroll: bool = True  # like a phone: the content follows the hand (hand or swipe up = scroll down)

    def __post_init__(self) -> None:
        _require(
            min(self.wake_hold_s, self.sleep_hold_s, self.mute_hold_s) >= 0 and self.sleep_after_s > 0,
            "control timings must be positive",
        )
        _require(0 < self.pinch_on < self.pinch_off, "control.pinch_on must be > 0 and < pinch_off")
        _require(0 < self.precision <= 1, "control.precision must be in (0, 1]")
        _require(self.drag_start >= 0, "control.drag_start must not be negative")
        _require(self.click_rollback_s >= 0, "control.click_rollback_s must not be negative")
        _require(0 <= self.region_left < self.region_right <= 1, "control region x must satisfy 0 <= left < right <= 1")
        _require(0 <= self.region_top < self.region_bottom <= 1, "control region y must satisfy 0 <= top < bottom <= 1")
        _require(self.smoothing_min_cutoff > 0 and self.smoothing_beta >= 0, "invalid smoothing parameters")
        _require(
            min(self.hold_grace_s, self.volume_hold_s, self.scroll_start_s, self.switch_hold_s) >= 0
            and self.volume_repeat_s > 0
            and self.switch_max_speed > 0,
            "gesture timings must not be negative (volume_repeat_s and switch_max_speed > 0)",
        )
        _require(self.scroll_gain > 0 and self.swipe_notches > 0, "scroll_gain and swipe_notches must be positive")
        _require(
            self.swipes_for in ("auto", "videos", "slides"), 'control.swipes_for must be "auto", "videos" or "slides"'
        )
        _require(self.swipe_rule in ("stroke", "model"), 'control.swipe_rule must be "stroke" or "model"')


@dataclass(frozen=True, slots=True)
class InterfaceSettings:
    """The on-screen overlay shown while the camera runs: a coloured edge around every screen and a status card."""

    screen_overlay: bool = True
    hint_seconds: float = 4.0  # the card lists the gestures this long after a mode change, then shrinks to a pill
    edge_width: int = 3  # pixels
    spotlight: bool = True  # during a presentation, darkens the screen except where the hand points
    lamp: bool = False  # in the dark, a white edge around the screen lights the hand
    #: Closing the window leaves Yeddin beside the clock, where there is such a place. Otherwise it quits.
    stay_when_closed: bool = True
    stay_explained: bool = False  # it was said once
    practised: bool = False  # the practice was shown: it comes by itself only the first time
    language: str = ""  # of everything the interface says; "" for the system's
    #: A keyboard on the screen when the hand clicks into a text field, in this language ("" for the system's).
    keyboard: bool = True
    keyboard_language: str = ""

    def __post_init__(self) -> None:
        _require(self.hint_seconds >= 0, "hint_seconds must not be negative")
        _require(1 <= self.edge_width <= 12, "edge_width must be 1..12")


@dataclass(frozen=True, slots=True)
class UpdateSettings:
    """Looking for a newer version (yeddin.ui.updates), and what came of it."""

    check: bool = True
    asked: float = 0.0  # when GitHub last answered, in seconds since 1970
    newest: str = ""  # what it answered
    told: str = ""  # the last version there was a notification about


@dataclass(frozen=True, slots=True)
class Settings:
    camera: CameraSettings = field(default_factory=CameraSettings)
    tracking: TrackingSettings = field(default_factory=TrackingSettings)
    control: ControlSettings = field(default_factory=ControlSettings)
    interface: InterfaceSettings = field(default_factory=InterfaceSettings)
    updates: UpdateSettings = field(default_factory=UpdateSettings)

    @classmethod
    def load(cls, path: Path) -> Settings:
        """Read settings from ``path``; a missing or unreadable file gives the defaults."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Ignoring unreadable settings file %s: %s", path, exc)
            return cls()
        if not isinstance(data, Mapping):
            log.warning("Ignoring settings file %s: top level is not an object", path)
            return cls()
        return _from_mapping(cls, _up_to_date(data))

    def save(self, path: Path) -> None:
        """Write atomically (temp file + rename) so a crash never leaves a half-written file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        changed = {"version": _VERSION, **_difference(asdict(self), asdict(Settings()))}
        payload = json.dumps(changed, indent=2, default=_json_default)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            Path(tmp).replace(path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


# ----------------------------------------------------------------------------------------------- helpers
_VERSION = 2
#: Files from before versions held every value. These are defaults of that time, since improved: not anyone's choice.
_OLD_DEFAULTS: dict[str, dict[str, object]] = {
    "control": {"enabled_on_start": False, "smoothing_min_cutoff": 1.0, "smoothing_beta": 10.0},
}


def _up_to_date(data: Mapping[str, Any]) -> Mapping[str, Any]:
    version = data.get("version", 0)
    if version == 0:
        data = _without_old_defaults(data)
    camera = data.get("camera")
    if version in (0, 1) and isinstance(camera, Mapping) and camera.get("zoom", 1.0) != 1.0:
        data = {**data, "camera": {"auto_zoom": False, **camera}}  # chosen by hand, before Yeddin could do it itself
    return data


def _without_old_defaults(data: Mapping[str, Any]) -> dict[str, Any]:
    kept = dict(data)
    for section, old in _OLD_DEFAULTS.items():
        if isinstance(values := kept.get(section), Mapping):
            kept[section] = {k: v for k, v in values.items() if k not in old or v != old[k]}
    return kept


def _difference(values: Mapping[str, Any], defaults: Mapping[str, Any]) -> dict[str, Any]:
    """The part of ``values`` that isn't in ``defaults``, section by section."""
    changed: dict[str, Any] = {}
    for key, value in values.items():
        if isinstance(value, Mapping):
            if section := _difference(value, defaults[key]):
                changed[key] = section
        elif value != defaults[key]:
            changed[key] = value
    return changed


def _json_default(value: object) -> object:
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"Cannot serialise {type(value).__name__}")


def _from_mapping[T](cls: type[T], data: Mapping[str, Any]) -> T:
    """Build dataclass ``cls`` from ``data`` field by field, keeping defaults for anything invalid."""
    hints = get_type_hints(cls)
    kwargs: dict[str, Any] = {}
    for f in fields(cls):  # type: ignore[arg-type]
        if f.name not in data:
            continue
        expected, raw = hints[f.name], data[f.name]
        try:
            if is_dataclass(expected):
                _require(isinstance(raw, Mapping), "expected an object")
                kwargs[f.name] = _from_mapping(expected, raw)  # type: ignore[arg-type]
            else:
                kwargs[f.name] = _coerce(expected, raw)
        except (TypeError, ValueError) as exc:
            log.warning("Setting %s.%s=%r ignored: %s", cls.__name__, f.name, raw, exc)
    try:
        return cls(**kwargs)
    except ValueError as exc:
        log.warning("Invalid %s (%s); using defaults", cls.__name__, exc)
        return cls()


def _coerce(expected: type, raw: Any) -> Any:
    if expected is bool:
        _require(isinstance(raw, bool), "expected true/false")
        return raw
    if expected is str:
        _require(isinstance(raw, str), "expected a string")
        return raw
    if expected is int:
        _require(isinstance(raw, int) and not isinstance(raw, bool), "expected an integer")
        return raw
    if expected is float:
        _require(isinstance(raw, int | float) and not isinstance(raw, bool), "expected a number")
        return float(raw)
    if isinstance(expected, type) and issubclass(expected, Enum):
        return expected(raw)
    raise TypeError(f"unsupported setting type {expected!r}")
