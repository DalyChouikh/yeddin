"""The app behind the interface: starts and stops the camera, keeps the settings, feeds the frames to the window."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import astuple, replace
from enum import StrEnum
from typing import Any

from PySide6.QtCore import Property, QObject, QSysInfo, QThread, QTimer, QUrl, QUrlQuery, Signal, Slot
from PySide6.QtGui import QDesktopServices, QImage

from yeddin import __version__
from yeddin.application.engine import FrameResult
from yeddin.application.framing import WHOLE
from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.light import Lamp
from yeddin.application.mouse_control import region_in_image
from yeddin.application.practice import PracticeOutput
from yeddin.core.session import from_store
from yeddin.core.settings import ControlSettings, Settings
from yeddin.core.version import is_newer
from yeddin.domain.hand import Hand, Handedness
from yeddin.domain.ports import ControlNotAllowedError
from yeddin.ui.access import DENIED, with_camera_access
from yeddin.ui.gesture_guide import hints
from yeddin.ui.language import language_for, wanted_languages
from yeddin.ui.practice import PracticeModel
from yeddin.ui.status import StatusModel
from yeddin.ui.worker import FramePacket, TrackingWorker

log = logging.getLogger(__name__)

STATS_REFRESH_MS = 500
STOP_TIMEOUT_MS = 3000
#: The slider "Reach" scales the active region around its centre: a small region crosses the screen with a small move.
REACH_MIN, REACH_MAX = 0.6, 1.8
FEEDBACK = "https://github.com/DalyChouikh/yeddin/issues/new"
DOWNLOADS = "https://github.com/DalyChouikh/yeddin/releases/latest"
_BASE = ControlSettings()
#: What is only on or off: the name in the interface, and where it is in the settings.
_SWITCHES = {
    "autoZoom": ("camera", "auto_zoom"),
    "mirror": ("camera", "mirror"),
    "natural": ("control", "natural_scroll"),
    "overlay": ("interface", "screen_overlay"),
    "spotlight": ("interface", "spotlight"),
    "lamp": ("interface", "lamp"),
    "keyboard": ("interface", "keyboard"),
    "stays": ("interface", "stay_when_closed"),
    "updates": ("updates", "check"),
}


class Phase(StrEnum):
    IDLE = "idle"
    STARTING = "starting"
    LIVE = "live"
    STOPPING = "stopping"
    ERROR = "error"


def with_reach(control: ControlSettings, reach: float) -> ControlSettings:
    """The default region ``reach`` times as large, kept inside the image."""

    def span(low: float, high: float) -> tuple[float, float]:
        half = min((high - low) * reach / 2, 0.48)
        centre = min(max((low + high) / 2, half + 0.02), 0.98 - half)
        return round(centre - half, 3), round(centre + half, 3)

    left, right = span(_BASE.region_left, _BASE.region_right)
    top, bottom = span(_BASE.region_top, _BASE.region_bottom)
    return replace(control, region_left=left, region_right=right, region_top=top, region_bottom=bottom)


def reach_of(control: ControlSettings) -> float:
    reach = (control.region_bottom - control.region_top) / (_BASE.region_bottom - _BASE.region_top)
    return min(max(reach, REACH_MIN), REACH_MAX)


def feedback_url() -> QUrl:
    """A new issue, with what is asked for first already in it. The browser opens it; nothing is sent before the user
    sends it."""
    url, query = QUrl(FEEDBACK), QUrlQuery()
    query.addQueryItem("body", f"\n\n\nYeddin {__version__}, {QSysInfo.prettyProductName()}")
    url.setQuery(query)
    return url


class Backend(QObject):
    phaseChanged = Signal()
    messageChanged = Signal()
    enabledChanged = Signal()
    optionsChanged = Signal()
    frameChanged = Signal()
    searchedChanged = Signal()
    statsChanged = Signal()
    practiceChanged = Signal()
    lampChanged = Signal()
    clicked = Signal()  # the hand clicked with the left button
    hideAsked = Signal()
    quitAsked = Signal()
    _answered = Signal(bool)  # from the thread that asked for permission

    def __init__(
        self,
        settings: Settings,
        save_settings: Callable[[Settings], None],
        version: str = __version__,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings, self._version = settings, version
        self._save_settings = save_settings
        self._phase = Phase.IDLE
        self._message = ""
        self._enabled = settings.control.enabled_on_start
        self._thread: QThread | None = None
        self._worker: TrackingWorker | None = None
        self._restart = False
        self._refusal: ControlNotAllowedError | None = None
        self._granted: Callable[[], bool] | None = None
        self._look = QTimer(self, interval=1000)
        self._look.timeout.connect(self._start_if_granted)
        self._asking = False
        self._answered.connect(self._on_answered)
        self._fps = self._latency = 0.0
        self._clicks = 0
        self.image: QImage | None = None
        self.hands: tuple[Hand, ...] = ()
        self._searched = WHOLE
        self.doing = StatusModel(settings.interface.hint_seconds, self)
        self._describe(settings.control)
        self._practice: PracticeModel | None = None
        self.presenting = False
        self._lamp = Lamp()
        #: Set by the interface: whether an icon beside the clock can bring the window back, and whether it shows.
        self.has_tray: Callable[[], bool] = lambda: False
        self.shown = True
        self._stats = QTimer(self, interval=STATS_REFRESH_MS)
        self._stats.timeout.connect(self.statsChanged)

    # ------------------------------------------------------------------------------------------- properties
    phase = Property(str, lambda self: self._phase.value, notify=phaseChanged)
    message = Property(str, lambda self: self._message, notify=messageChanged)
    #: After an error: the button asks the system for permission instead of only trying again.
    canAsk = Property(
        bool, lambda self: self._refusal is not None and self._refusal.ask is not None, notify=messageChanged
    )
    fps = Property(float, lambda self: self._fps, notify=statsChanged)
    latency = Property(float, lambda self: self._latency, notify=statsChanged)
    hotkey = Property(str, lambda self: self._settings.control.hotkey, constant=True)
    status = Property(QObject, lambda self: self.doing, constant=True)
    version = Property(str, lambda self: self._version, constant=True)
    language = Property(
        str,
        lambda self: language_for(self._settings.interface.language, wanted_languages()),
        notify=optionsChanged,
    )
    #: The practice while it runs, else null.
    practice = Property(QObject, lambda self: self._practice, notify=practiceChanged)

    def _get_enabled(self) -> bool:
        return self._enabled

    def _set_enabled(self, enabled: bool) -> None:
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if self._worker is not None:
            self._worker.set_control_enabled(enabled)
        self._settings = replace(
            self._settings, control=replace(self._settings.control, enabled_on_start=enabled)
        )  # remembered
        self._save()
        self.enabledChanged.emit()

    enabled = Property(bool, _get_enabled, _set_enabled, notify=enabledChanged)

    @property
    def state(self) -> Phase:
        return self._phase

    @property
    def live(self) -> bool:
        return self._phase is Phase.LIVE

    def toggle_control(self) -> None:
        self._set_enabled(not self._enabled)

    @property
    def settings(self) -> Settings:
        return self._settings

    def _options(self) -> dict[str, Any]:
        s = self._settings
        left, top, right, bottom = region_in_image(s.control, mirrored=s.camera.mirror)
        return {
            "camera": s.camera.index,
            "autoZoom": s.camera.auto_zoom,
            "zoom": s.camera.zoom,
            "mirror": s.camera.mirror,
            "leftHand": s.control.dominant_hand is Handedness.LEFT,
            "reach": reach_of(s.control),
            "scroll": s.control.scroll_gain / _BASE.scroll_gain,
            "natural": s.control.natural_scroll,
            "swipesFor": s.control.swipes_for,
            "spotlight": s.interface.spotlight,
            "lamp": s.interface.lamp,
            "overlay": s.interface.screen_overlay,
            "keyboard": s.interface.keyboard,
            "stays": s.interface.stay_when_closed,
            "canStay": self.has_tray(),
            "updates": s.updates.check,
            "canUpdate": self.can_update,
            "newer": self.newer_version,
            "region": [left, top, right, bottom],
        }

    options = Property(dict, _options, notify=optionsChanged)

    @Slot(str, "QVariant")
    def setOption(self, name: str, value: Any) -> None:
        s = self._settings
        match name:
            case "camera":
                s = replace(s, camera=replace(s.camera, index=int(value), far_aspect=0.0))
            case "zoom":
                s = replace(s, camera=replace(s.camera, zoom=round(float(value), 1)))
            case "leftHand":
                hand = Handedness.LEFT if value else Handedness.RIGHT
                s = replace(s, control=replace(s.control, dominant_hand=hand))
            case "reach":
                s = replace(s, control=with_reach(s.control, float(value)))
            case "scroll":
                s = replace(s, control=replace(s.control, scroll_gain=round(float(value) * _BASE.scroll_gain)))
            case "swipesFor":
                s = replace(s, control=replace(s.control, swipes_for=str(value)))
            case "language":
                s = replace(s, interface=replace(s.interface, language=str(value)))
            case _ if name in _SWITCHES:
                section, field = _SWITCHES[name]
                s = replace(s, **{section: replace(getattr(s, section), **{field: bool(value)})})
            case _:
                raise ValueError(f"unknown option {name!r}")
        self._apply(s)

    @Slot(result=bool)
    def windowClosing(self) -> bool:
        """The window's X was clicked. True if that ends Yeddin."""
        ends = not (self._settings.interface.stay_when_closed and self.has_tray())
        (self.quitAsked if ends else self.hideAsked).emit()
        return ends

    def keyboard_speaks(self, language: str) -> None:
        self._settings = replace(
            self._settings, interface=replace(self._settings.interface, keyboard_language=language)
        )
        self._save()

    def speaks(self, on: bool) -> None:
        """Somebody speaks to the keyboard, or no longer does."""
        if self._worker is not None:
            self._worker.set_speaking(on)

    def presents(self, on: bool) -> None:
        """A presentation has begun, or is over."""
        self.presenting = on
        if self._worker is not None:
            self._worker.set_presenting(on)

    def explained(self) -> None:
        self._settings = replace(self._settings, interface=replace(self._settings.interface, stay_explained=True))
        self._save()

    @Slot(str, result="QVariantList")
    def hintsFor(self, mode: str) -> list[dict[str, str]]:
        c = self._settings.control
        slides = c.swipes_for == "slides" or (c.swipes_for == "auto" and self.presenting)
        return hints(ControlState(mode), natural=c.natural_scroll, slides=slides)

    def _describe(self, control: ControlSettings) -> None:
        self.doing.natural = control.natural_scroll

    @Slot()
    def sendFeedback(self) -> None:
        QDesktopServices.openUrl(feedback_url())

    # ----------------------------------------------------------------------------------------- new versions
    @property
    def can_update(self) -> bool:
        return not from_store()

    @property
    def newer_version(self) -> str:
        """The number of a version newer than this one, if one is known and wanted."""
        updates = self._settings.updates
        known = self.can_update and updates.check and is_newer(updates.newest, self._version)
        return updates.newest if known else ""

    def answered(self, newest: str, at: float) -> None:
        """GitHub said what the ``newest`` version is."""
        before, updates = self.newer_version, self._settings.updates
        updates = replace(updates, asked=at, newest=newest)
        self._settings = replace(self._settings, updates=updates)
        self._save()
        if self.newer_version != before:
            self.optionsChanged.emit()

    def told(self, version: str) -> None:
        self._settings = replace(self._settings, updates=replace(self._settings.updates, told=version))
        self._save()

    @Slot()
    def openDownloads(self) -> None:
        QDesktopServices.openUrl(QUrl(DOWNLOADS))

    def _save(self) -> None:
        try:
            self._save_settings(self._settings)
        except OSError as exc:
            log.error("Could not save settings: %s", exc)

    def _apply(self, settings: Settings) -> None:
        before, self._settings = self._settings, settings
        if settings == before:
            return
        self._save()
        if self._worker is not None and settings.camera != before.camera:
            self._restart = True  # another image: the camera has to be opened again
            self._stop()
        elif self._worker is not None and settings.control != before.control:
            self._worker.set_control(settings, self._practice.output if self._practice else None)
        self._describe(settings.control)
        self.optionsChanged.emit()

    # ----------------------------------------------------------------------------------------- the practice
    @Slot()
    def start(self) -> None:
        """The window's button. The first time, the practice comes with the camera."""
        if self._thread is None and not self._settings.interface.practised:
            self._begin_practice()
        self.toggle()

    @Slot()
    def practise(self) -> None:
        if self._practice is not None or self._phase in (Phase.STARTING, Phase.STOPPING):
            return
        output = self._begin_practice()
        if self._worker is not None:
            self._worker.set_control(self._settings, output)
        else:
            self._refusal = None  # nothing here needs the system's permission
            self.toggle()

    def _begin_practice(self) -> PracticeOutput:
        self._practice = PracticeModel(self._go_to, self)
        self._practice.finished.connect(self.endPractice)
        self.practiceChanged.emit()
        return self._practice.output

    def _go_to(self, state: ControlState) -> None:
        if self._worker is not None:
            self._worker.go_to(state)

    @Slot()
    def endPractice(self) -> None:
        """From here on, the hand controls the computer."""
        if (practice := self._practice) is None:
            return
        self._practice = None
        if self._worker is not None:
            # The hand that ended it with the gesture for waking up doesn't have to make it again.
            self._worker.set_control(self._settings, None, ControlState.MOUSE if practice.by_hand else None)
        self.practiceChanged.emit()
        practice.deleteLater()

    # ------------------------------------------------------------------------------------------- the camera
    @Slot()
    def toggle(self) -> None:
        if self._asking:
            return
        if self._thread is not None:
            self._restart = False
            self._stop()
        elif self._refusal is not None and self._refusal.ask is not None:
            self._ask(self._refusal.ask)
        else:
            self._start()

    def _set_phase(self, phase: Phase, message: str = "") -> None:
        if message != self._message:
            self._message = message
            self.messageChanged.emit()
        if phase is not self._phase:
            self._phase = phase
            self.phaseChanged.emit()

    def _start(self) -> None:
        self._refusal = None
        self._look.stop()
        self._asking = True
        self._set_phase(Phase.STARTING)
        with_camera_access(self, self._on_camera_access)

    def _on_camera_access(self, granted: bool) -> None:
        self._asking = False
        if granted:
            self._run()
        else:
            self._set_phase(Phase.ERROR, DENIED)

    def _ask(self, ask: Callable[[], bool]) -> None:
        """Put the question to the system on a thread: it lasts until the user has answered."""
        self._asking = True
        self._set_phase(Phase.STARTING, "Waiting for your answer")
        threading.Thread(target=lambda: self._answered.emit(ask()), name="yeddin-permission", daemon=True).start()

    @Slot(bool)
    def _on_answered(self, granted: bool) -> None:
        self._asking = False
        refusal = self._refusal
        if granted or refusal is None:
            self._start()
        elif refusal.then:  # the answer is given elsewhere
            self._refusal = None
            self._set_phase(Phase.ERROR, refusal.then)
        else:
            self._set_phase(Phase.ERROR, str(refusal))

    def _run(self) -> None:
        self._thread = QThread(self)
        self._worker = TrackingWorker(
            self._settings, self._enabled, self._practice.output if self._practice is not None else None
        )
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.frame_ready.connect(self._on_frame)
        self._worker.status_changed.connect(self._on_status)
        self._worker.failed.connect(self._on_failed)
        self._worker.refused.connect(self._on_refused)
        self._worker.used_from_afar.connect(self._on_used_from_afar)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.start()
        self._stats.start()

    def _stop(self) -> None:
        if self._worker is not None and self._phase is not Phase.STOPPING:
            self._set_phase(Phase.STOPPING, "Stopping" if self._phase is Phase.STARTING else "")
            self._worker.stop()

    @Slot(object)
    def _on_frame(self, packet: FramePacket) -> None:
        self.show(packet)
        if self._worker is not None:
            self._worker.frame_consumed()

    def show(self, packet: FramePacket) -> None:
        frame = packet.frame.frame
        self.image, self.hands = packet.image, frame.tracking.hands
        if frame.searched != self._searched:
            self._searched = frame.searched
            self.searchedChanged.emit()
        self._fps, self._latency = frame.fps, frame.inference_ms
        if self._phase is Phase.STARTING:
            self._set_phase(Phase.LIVE)
        self.doing.show(packet.frame.control, needs_light=frame.needs_light and self._practice is None)
        if self._practice is not None:
            if not self._settings.interface.practised:
                self._settings = replace(self._settings, interface=replace(self._settings.interface, practised=True))
                self._save()
            self._practice.show(frame, packet.frame.control, self._settings.control.dominant_hand)
        self._light(frame, packet.frame.control)
        clicks, before = packet.frame.control.clicks, self._clicks
        self._clicks = clicks
        self.frameChanged.emit()
        if clicks > before and self._practice is None:
            self.clicked.emit()

    def _light(self, frame: FrameResult, control: ControlStatus) -> None:
        before = self.lit
        hand = bool(frame.tracking.hands) and control.state is not ControlState.DISABLED
        self._lamp.update(
            frame.tracking.timestamp_ms / 1000, hand=hand, needed=frame.needs_light, brightness=frame.brightness
        )
        if self.lit != before:
            self.lampChanged.emit()

    @property
    def lit(self) -> bool:
        """Whether the edge of the screen lights the hand."""
        return self._lamp.on and self.live and self._settings.interface.lamp and self._practice is None

    #: where in the picture hands are searched (left, top, width, height), which is what their points are fractions of
    searched = Property(list, lambda self: list(astuple(self._searched)), notify=searchedChanged)

    @Slot(str)
    def _on_status(self, text: str) -> None:
        if self._phase is Phase.STARTING:
            self._set_phase(Phase.STARTING, text)

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._restart = False
        self._set_phase(Phase.ERROR, message)

    @Slot(float)
    def _on_used_from_afar(self, aspect: float) -> None:
        """The next time, the camera begins with large pictures."""
        if self._settings.camera.far_aspect == 0:
            self._settings = replace(self._settings, camera=replace(self._settings.camera, far_aspect=aspect))
            self._save()

    @Slot(object)
    def _on_refused(self, refusal: ControlNotAllowedError) -> None:
        self._refusal, self._granted = refusal, refusal.granted
        self._on_failed(str(refusal))
        if refusal.granted is not None:
            self._look.start()

    @Slot()
    def _start_if_granted(self) -> None:
        if self._thread is None and not self._asking and self._granted is not None and self._granted():
            self._start()

    @Slot()
    def _on_thread_finished(self) -> None:
        if self._thread is not None:
            self._thread.wait()
            self._thread.deleteLater()
        # The worker goes with this last reference, on this thread. With deleteLater its own thread would delete it at
        # the same moment, and the app would crash now and then.
        self._thread = self._worker = None
        self._stats.stop()
        self._lamp = Lamp()
        self.presenting = False
        self.hands = ()
        self.doing.clear()
        if self._restart:
            self._restart = False
            self._start()
            return
        self.endPractice()
        if self._phase is not Phase.ERROR:
            self._set_phase(Phase.IDLE)

    def close(self) -> bool:
        """Turn the camera off. False if it doesn't stop, as when its driver hangs."""
        if self._thread is None:
            return True
        self._restart = False
        if self._worker is not None:
            self._worker.stop()
        self._thread.quit()  # the worker's own ``finished`` would arrive on this thread, which waits here
        if not self._thread.wait(STOP_TIMEOUT_MS):
            log.warning("The tracking thread did not stop within %d ms", STOP_TIMEOUT_MS)
            return False
        return True
