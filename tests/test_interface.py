"""The interface without a camera or a graphics card: what the QML binds to, and that every window loads cleanly."""

import gc
import json
import logging
import os
import sys
import threading
import time
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"

import build_shaders
from PySide6.QtCore import QEventLoop, QPointF, QRect, QRectF, QSysInfo, Qt, QTimer, QUrl, QUrlQuery
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_gesture_control import Rig
from yeddin import __version__
from yeddin.application.engine import FrameResult
from yeddin.application.gesture_control import ControlState, ControlStatus
from yeddin.application.practice import STEPS
from yeddin.application.session import SessionFrame
from yeddin.application.voice_typing import VoiceTyping
from yeddin.core.settings import ControlSettings, InterfaceSettings, Settings
from yeddin.domain.gestures import Pose
from yeddin.domain.hand import Handedness, TrackingResult
from yeddin.domain.ports import ControlNotAllowedError, FrameSourceError, MouseButton, SystemKey
from yeddin.ui import backend as backend_module
from yeddin.ui import keyboard as keyboard_module
from yeddin.ui import overlay as overlay_module
from yeddin.ui import packs
from yeddin.ui import worker as worker_module
from yeddin.ui.app import Interface, in_sight, prepare
from yeddin.ui.backend import REACH_MAX, REACH_MIN, Backend, Phase, feedback_url, reach_of, with_reach
from yeddin.ui.gesture_guide import HINTS, hints, hold_title
from yeddin.ui.hand_shape import draw_hand
from yeddin.ui.items import hand_shapes
from yeddin.ui.status import StatusModel
from yeddin.ui.worker import FramePacket, TrackingWorker, to_qimage

MOUSE, SWIPE, SLEEPING, OFF = ControlState.MOUSE, ControlState.SWIPE, ControlState.SLEEPING, ControlState.DISABLED
ENGLISH = Settings(interface=InterfaceSettings(language="en"))  # whatever this computer speaks


@pytest.fixture(scope="module")
def app():
    prepare()
    return QApplication.instance() or QApplication(sys.argv[:1])


@pytest.fixture(autouse=True)
def nothing_left_over():
    """Destroy the last test's Qt objects here and now. Python would do it whenever it likes, also in a camera thread,
    and Qt can't stop a timer from another thread: it fires later for an object that is gone, which is a crash."""
    gc.collect()


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class FakeWorkers:
    """Stands in for the tracking thread."""

    def __init__(self, backend, monkeypatch):
        self.controls, self.starts, self.stops, self.enabled = [], 0, 0, []
        self.practices, self.states = [], []
        self.backend = backend
        monkeypatch.setattr(backend, "_start", self._start)

    def _start(self):
        self.starts += 1
        self.backend._thread = self.backend._worker = self
        self.backend._set_phase(Phase.STARTING)

    def stop(self):
        self.stops += 1

    def set_control(self, settings, practice=None, state=None):
        self.controls.append(settings.control)
        self.practices.append(practice)
        self.states.append(state)

    def go_to(self, state):
        self.states.append(state)

    def set_control_enabled(self, enabled):
        self.enabled.append(enabled)

    def frame_consumed(self): ...

    def deleteLater(self): ...

    def quit(self): ...

    def wait(self, *_):
        return True


@pytest.fixture
def saved():
    return []


@pytest.fixture
def backend(app, saved):
    return Backend(Settings(), saved.append)


def packet(status, *, size=(64, 48), **more):
    rgb = np.zeros((size[1], size[0], 3), np.uint8)
    frame = FrameResult(rgb, TrackingResult(0, (), 12.0), 30.0, 12.0, **more)
    return FramePacket(to_qimage(rgb), SessionFrame(frame, status))


# --------------------------------------------------------------------------------------------------- the status
def test_hints_open_after_a_mode_change_and_close_again(app):
    status = StatusModel(hint_seconds=0.05)
    status.show(ControlStatus(MOUSE))
    assert status.expanded
    assert [h["action"] for h in status.hints][:2] == ["Move", "Click, drag"]
    wait(120)
    assert not status.expanded
    status.show(ControlStatus(SWIPE))
    assert status.expanded
    status.show(ControlStatus(OFF))
    assert not status.expanded


def test_a_held_pose_says_what_it_leads_to(app):
    status = StatusModel(4)
    status.show(ControlStatus(MOUSE, Pose.OPEN_PALM, 0.5, SWIPE))
    assert (status.title, status.goal, status.hold) == ("Swipe", "swipe", 0.5)
    status.show(ControlStatus(SLEEPING, Pose.OPEN_PALM, 0.5, MOUSE))
    assert status.title == "Waking up"
    assert hold_title(MOUSE, SLEEPING) == "Going to sleep"
    status.show(ControlStatus(MOUSE, Pose.FIST, 0.5, SystemKey.MUTE))
    assert (status.title, status.goal) == ("Mute", "mute")


def test_a_click_shows_once_and_stays_readable(app, monkeypatch):
    now = [10.0]
    monkeypatch.setattr("yeddin.ui.status.time.monotonic", lambda: now[0])
    status, clicks = StatusModel(0), []
    status.pressed.connect(lambda: clicks.append(1))
    status.show(ControlStatus(MOUSE, button=MouseButton.LEFT))
    status.show(ControlStatus(MOUSE, button=MouseButton.LEFT))
    status.show(ControlStatus(MOUSE))
    assert (clicks, status.detail) == ([1], "Click")  # a click takes 0.1 s: too short to read
    now[0] += 1
    status.show(ControlStatus(MOUSE))
    assert status.detail == ""
    status.show(ControlStatus(MOUSE, button=MouseButton.LEFT))
    now[0] += 1
    status.show(ControlStatus(MOUSE, button=MouseButton.LEFT))
    assert status.detail == "Drag"


def test_that_more_light_helps_is_said_once(app, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("yeddin.ui.status.time.monotonic", lambda: now[0])
    status = StatusModel(0)

    def after(seconds, state=MOUSE, **kwargs):
        now[0] += seconds
        status.show(ControlStatus(state, **kwargs), needs_light=True)
        return status.detail

    assert after(0, OFF) == "", "nothing while control is off"
    assert after(1, SLEEPING) == "More light helps"
    assert after(1, button=MouseButton.LEFT) == "Click", "what the hand does comes first"
    assert after(2) == "More light helps"
    assert after(5) == ""
    assert after(60, SLEEPING) == "Hold an open hand"
    assert after(600) == "More light helps", "and again much later"


def test_frames_that_change_nothing_repaint_nothing(app):
    status, changes = StatusModel(0), []
    status.changed.connect(lambda: changes.append(1))
    for _ in range(5):
        status.show(ControlStatus(MOUSE, Pose.POINT, anchor=(0.5, 0.5)))
    assert len(changes) == 1


# ---------------------------------------------------------------------------------------------------- the guide
def test_every_awake_mode_shows_how_to_sleep_and_the_sound():
    for state in (MOUSE, SWIPE):
        assert {"Sleep", "Volume", "Mute", "Switch mode"} <= {h.action for h in HINTS[state]}
    assert [h.action for h in HINTS[SLEEPING]] == ["Wake"]


def test_a_flick_up_is_next_only_when_the_page_follows_the_hand():
    assert "Next, previous" in [h["action"] for h in hints(SWIPE)]
    assert "Previous, next" in [h["action"] for h in hints(SWIPE, natural=False)]


def test_for_slides_the_guide_shows_slides_and_no_music():
    actions = {h["gesture"]: h["action"] for h in hints(SWIPE, slides=True)}
    assert actions["Flick right or up"] == "Next slide"
    assert not {"Change track", "Play, pause"} & set(actions.values())
    assert "Flick right or down" in [h["gesture"] for h in hints(SWIPE, slides=True, natural=False)]


def test_every_pose_has_a_hand_that_can_be_drawn(app):
    assert set(hand_shapes()) == {p.value for p in Pose if p is not Pose.NONE}
    for shape in hand_shapes().values():
        image = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        draw_hand(painter, shape, QRectF(0, 0, 64, 64), QColor("white"))
        painter.end()
        alpha = np.frombuffer(image.constBits(), np.uint8).reshape(64, 64, 4)[..., 3]
        assert 0.15 < (alpha > 128).mean() < 0.75


# --------------------------------------------------------------------------------------------------- the backend
def test_reach_keeps_the_region_in_the_image_and_reads_back():
    base = ControlSettings()
    assert with_reach(base, 1.0) == base
    for reach in (REACH_MIN, 0.8, 1.3):
        c = with_reach(base, reach)
        assert reach_of(c) == pytest.approx(reach, abs=0.02)
    widest = with_reach(base, REACH_MAX)
    assert widest.region_left >= 0
    assert widest.region_right <= 1
    assert widest.region_bottom - widest.region_top > base.region_bottom - base.region_top


def test_settings_are_saved_and_reach_the_running_camera(backend, saved, monkeypatch):
    workers = FakeWorkers(backend, monkeypatch)
    backend.toggle()
    backend.show(packet(ControlStatus(MOUSE)))
    assert backend.phase == "live"
    backend.setOption("leftHand", True)
    assert saved[-1].control.dominant_hand is Handedness.LEFT
    assert workers.controls[-1] == saved[-1].control  # applied without stopping the camera
    assert workers.stops == 0
    backend.setOption("zoom", 2.0)  # another image: the camera has to be opened again
    assert workers.stops == 1
    backend._on_thread_finished()
    assert workers.starts == 2
    with pytest.raises(ValueError, match="unknown option"):
        backend.setOption("colour", 1)


def test_an_unchanged_option_is_not_saved(backend, saved):
    backend.setOption("natural", backend.options["natural"])
    assert saved == []


class FakeSession:
    source_description, far_aspect = "nothing", 0.0

    def __enter__(self):
        return self

    def __exit__(self, *_): ...
    def set_control_enabled(self, _): ...

    def step(self):
        time.sleep(0.01)


def test_closing_while_the_camera_runs_does_not_hang(backend, monkeypatch):
    monkeypatch.setattr(worker_module, "build_session", lambda *_, **__: FakeSession())
    backend.toggle()
    thread = backend._thread
    wait(100)
    began = time.monotonic()
    backend.close()
    assert time.monotonic() - began < 1.0
    assert thread.isFinished()


def test_a_camera_used_from_far_away_is_remembered_without_a_restart(backend, saved, monkeypatch):
    class Far(FakeSession):
        far_aspect = 4 / 3

    built = []
    monkeypatch.setattr(worker_module, "build_session", lambda *_, **__: built.append(1) or Far())
    backend.toggle()
    wait(150)
    assert [s.camera.far_aspect for s in saved] == [4 / 3]
    assert built == [1]
    backend.setOption("camera", 1)
    assert saved[-1].camera.far_aspect == 0, "another camera"
    backend.close()


def refuse(error):
    def build_session(*_, **__):
        raise error

    return build_session


def test_without_permission_the_button_asks_for_it_and_then_starts(backend, monkeypatch):
    asked = []
    refusal = ControlNotAllowedError("Please allow it.", ask=lambda: asked.append(1) or True)
    monkeypatch.setattr(worker_module, "build_session", refuse(refusal))
    backend.toggle()
    wait(150)
    assert (backend.phase, backend.message, backend.canAsk) == ("error", "Please allow it.", True)
    monkeypatch.setattr(worker_module, "build_session", lambda *_, **__: FakeSession())
    backend.toggle()
    wait(150)
    assert asked
    assert (backend.phase, backend.canAsk) == ("starting", False), "it runs; no picture has come yet"
    backend.close()


def test_a_permission_given_elsewhere_is_looked_at_again(backend, monkeypatch):
    refusal = ControlNotAllowedError("Please allow it.", ask=lambda: False, then="Then try again.")
    monkeypatch.setattr(worker_module, "build_session", refuse(refusal))
    backend.toggle()
    wait(150)
    backend.toggle()
    wait(150)
    assert (backend.phase, backend.message, backend.canAsk) == ("error", "Then try again.", False)


def test_starting_and_stopping_many_times_is_safe(backend, monkeypatch):
    """The worker used to be deleted on its own thread, while this one let go of it. Now and then the app crashed."""

    def build_session(*_, **__):
        raise FrameSourceError("no camera")

    monkeypatch.setattr(worker_module, "build_session", build_session)
    deleted_there = []
    for _ in range(50):
        backend.toggle()
        # Only heard when Qt deletes it, not when Python does.
        backend._worker.destroyed.connect(lambda: deleted_there.append(1), Qt.ConnectionType.DirectConnection)
        end = time.monotonic() + 5
        while backend._thread is not None and time.monotonic() < end:
            wait(0)
        assert (backend._thread, backend.message) == (None, "no camera")
    assert not deleted_there


def test_it_starts_by_itself_once_the_permission_is_given(backend, monkeypatch):
    given = []
    refusal = ControlNotAllowedError("Please allow it.", lambda: False, "Switch it on.", lambda: bool(given))
    monkeypatch.setattr(worker_module, "build_session", refuse(refusal))
    backend._look.setInterval(20)
    backend.toggle()
    wait(150)
    backend.toggle()
    wait(150)
    assert (backend.phase, backend.message) == ("error", "Switch it on.")
    monkeypatch.setattr(worker_module, "build_session", lambda *_, **__: FakeSession())
    given.append(1)
    wait(150)
    assert backend.phase == "starting"
    assert not backend._look.isActive()
    backend.close()


def test_control_can_be_switched_off_while_the_camera_runs(backend, saved, monkeypatch):
    workers = FakeWorkers(backend, monkeypatch)
    backend.toggle()
    backend.enabled = not backend.enabled
    assert workers.enabled == [False]
    assert saved[-1].control.enabled_on_start is False  # the next start remembers it


def test_an_error_stays_on_screen_after_the_thread_ended(backend, monkeypatch):
    FakeWorkers(backend, monkeypatch)
    backend.toggle()
    backend._on_failed("No camera")
    backend._on_thread_finished()
    assert (backend.phase, backend.message) == ("error", "No camera")


# -------------------------------------------------------------------------------------------------- the practice
def test_the_first_start_from_the_window_brings_the_practice_and_only_that_one(backend, saved, monkeypatch):
    workers = FakeWorkers(backend, monkeypatch)
    backend.start()
    assert backend.practice is not None
    assert saved == [], "not shown yet: the camera may fail"
    backend.show(packet(ControlStatus(SLEEPING)))
    assert saved[-1].interface.practised
    backend.endPractice()
    assert backend.practice is None
    assert (workers.practices, workers.states) == ([None], [None]), "from here on, the computer, and asleep"
    backend._on_thread_finished()
    backend.start()
    assert backend.practice is None


def test_from_the_tray_there_is_no_practice(backend, monkeypatch):
    FakeWorkers(backend, monkeypatch)
    backend.toggle()
    assert backend.practice is None


def test_the_practice_can_be_repeated_and_keeps_changed_settings(backend, saved, monkeypatch):
    workers = FakeWorkers(backend, monkeypatch)
    backend.toggle()
    backend.show(packet(ControlStatus(MOUSE)))
    backend.practise()
    output = backend._practice.output
    assert workers.practices == [output]
    backend.show(packet(ControlStatus(MOUSE)))
    assert workers.states[-1] is SLEEPING, "it begins with waking up"
    backend.setOption("leftHand", True)
    assert workers.practices == [output, output]
    assert workers.controls[-1].dominant_hand is Handedness.LEFT


def test_finished_by_hand_the_hand_is_in_control_at_once(backend, monkeypatch):
    workers = FakeWorkers(backend, monkeypatch)
    backend.toggle()
    backend.show(packet(ControlStatus(MOUSE)))
    backend.practise()
    backend._practice._p.by_hand = True
    backend._practice.finished.emit()
    assert backend.practice is None
    assert workers.states[-1] is MOUSE


def test_in_the_practice_nothing_reaches_the_computer(backend, monkeypatch):
    """With the real thread: its controller drives the practice, also while control is switched off."""
    seen = []

    class Session(FakeSession):
        def set_control_enabled(self, enabled):
            seen.append(enabled)

        def replace_control(self, control):
            seen.append(control)

    def build(_, progress, pointer, keys):
        seen.append((pointer, keys))
        return Session()

    monkeypatch.setattr(worker_module, "build_session", build)
    monkeypatch.setattr(worker_module, "build_controller", lambda *outputs: outputs[1:])
    backend._enabled = False
    backend.practise()
    output = backend._practice.output
    wait(100)
    assert seen == [(output, output), True]
    backend.endPractice()
    wait(100)
    assert seen[2:] == [(), False], "the system's own mouse and keys"
    backend.close()


def test_stopping_the_camera_ends_the_practice(backend, monkeypatch):
    FakeWorkers(backend, monkeypatch)
    backend.start()
    backend._on_failed("No camera")
    backend._on_thread_finished()
    assert backend.practice is None
    backend.start()
    assert backend.practice is not None, "it was never shown"


def test_feedback_goes_to_the_projects_page_with_the_version_and_nothing_personal():
    url = feedback_url()
    assert url.toString().startswith("https://github.com/DalyChouikh/yeddin/issues/new?body=")
    body = QUrlQuery(url).queryItemValue("body", QUrl.ComponentFormattingOption.FullyDecoded).split()
    assert body[:2] == ["Yeddin", f"{__version__},"]
    assert " ".join(body[2:]) == QSysInfo.prettyProductName()


# --------------------------------------------------------------------------------------------------- the windows
@pytest.fixture
def interface(app, caplog):
    with caplog.at_level(logging.WARNING):
        i = Interface(ENGLISH, lambda _: None)
        yield i
        i.close()
    assert [r.message for r in caplog.records if "QML" in r.message] == []


@pytest.mark.parametrize(
    ("area", "expected"),
    [
        (QRect(0, 0, 1920, 1032), QRect(440, 167, 1040, 720)),  # the frame, not the window, is in the middle
        (QRect(0, 0, 1366, 720), QRect(163, 38, 1040, 666)),  # the taskbar takes 48 of 768 lines
        (QRect(-1024, 40, 1024, 700), QRect(-1008, 78, 992, 646)),
    ],
)
def test_the_window_opens_where_all_of_it_can_be_seen(area, expected):
    window = QRect(300, 200, 1040, 720)
    frame = window.adjusted(-8, -30, 8, 8)
    assert in_sight(window, frame, area) == expected


def test_stopped_while_it_gets_ready_it_never_opens_the_camera(app, monkeypatch):
    told, progress = [], []
    worker = TrackingWorker(Settings(), control_enabled=True)
    worker.status_changed.connect(told.append)
    worker.finished.connect(lambda: told.append("finished"))
    worker.failed.connect(told.append)

    def build(settings, progress, **others):
        worker.stop()
        progress(1, 2)  # of the hand model; from the source it is downloaded

    monkeypatch.setattr(worker_module, "build_session", build)
    worker.run()
    session = SimpleNamespace(set_control_enabled=progress.append, close=lambda: progress.append("closed"))
    monkeypatch.setattr(worker_module, "build_session", lambda *_, **others: session)
    worker.run()
    assert told == ["Getting ready", "finished"] * 2
    assert progress == [True, "closed"]


def test_every_screen_loads_without_a_qml_warning(interface):
    window, b = interface.window, interface.backend
    for sheet in ("settings", "guide", ""):
        window.setProperty("sheet", sheet)
        wait(40)
    b._set_phase(Phase.STARTING, "Opening the camera")
    for status in (
        ControlStatus(OFF), ControlStatus(SLEEPING), ControlStatus(SLEEPING, Pose.OPEN_PALM, 0.4, MOUSE),
        ControlStatus(MOUSE, Pose.POINT, anchor=(0.4, 0.4), button=MouseButton.LEFT),
        ControlStatus(SWIPE, action="Next track"),
    ):  # fmt: skip
        b.show(packet(status))
        wait(40)
    assert b.phase == "live"
    b._set_phase(Phase.ERROR, "The camera stopped sending frames")
    wait(40)


def test_the_whole_practice_shows_without_a_qml_warning(interface, monkeypatch):
    b = interface.backend
    workers = FakeWorkers(b, monkeypatch)
    interface.open()
    b.start()
    for _ in STEPS:
        practice = b._practice
        for status in (ControlStatus(SLEEPING), ControlStatus(MOUSE, Pose.POINT), ControlStatus(SWIPE)):
            b.show(packet(status))
            wait(15)
        assert not interface.island.property("wanted"), "the desktop has nothing to do with it"
        practice.skip()
    assert b.practice is None
    assert interface.island.property("wanted")
    b.practise()
    wait(20)
    interface.window.showMinimized()
    wait(50)
    assert b.practice is None, "nobody sees it, and the hand would do nothing"
    assert workers.practices[-1] is None
    b._thread = b._worker = None


def test_a_rows_tooltip_shows_when_the_mouse_rests_on_it(interface):
    window = interface.window
    interface.open()
    window.setProperty("sheet", "settings")
    wait(900)
    rows = [i for i in items(window.contentItem()) if i.property("tip")]
    assert len(rows) == 19
    (row,) = (r for r in rows if r.property("name") == "Reach")
    tooltip = window.findChild(QQuickItem, "tooltip")
    QTest.mouseMove(window, row.mapToScene(QPointF(30, 20)).toPoint())
    wait(150)
    assert not tooltip.property("open"), "only when it rests there"
    wait(700)
    assert (tooltip.property("open"), tooltip.property("text")) == (True, row.property("tip"))
    before = row.property("tip")
    interface.backend.setOption("language", "fr")
    wait(150)
    assert before != row.property("tip") == tooltip.property("text")
    window.setProperty("sheet", "")
    assert not tooltip.property("open"), "with the panel, not some time after it"


def items(under):
    """Also those of a Repeater, which have no parent for findChildren."""
    for item in under.childItems():
        yield item
        yield from items(item)


def test_no_two_rows_of_the_gestures_touch(app):
    """Two can light up at once. Both lists: in the window, and over the desktop."""
    interface = Interface(ENGLISH, lambda _: None)
    b = interface.backend
    b._set_phase(Phase.LIVE)
    b.doing.show(ControlStatus(SWIPE, Pose.PINCH_INDEX))
    interface.window.setProperty("sheet", "guide")
    wait(100)
    for window in (interface.window, interface.island):
        rows = [item for item in items(window.contentItem()) if item.objectName() == "hint" and item.isVisible()]
        sides = sorted((r.y(), r.y() + r.height()) for r in rows)
        assert len(sides) == len(HINTS[SWIPE])
        assert all(below[0] - above[1] >= 4 for above, below in pairwise(sides)), sides
        for row in rows:
            hand = next(item for item in row.childItems() if item.property("travel") is not None)
            assert hand.y() - hand.property("travel") >= 0, "the hand stays inside its row, also while it moves"
    interface.close()


class PaperSpeech:
    """A speech model that arrives as far as it is told to."""

    def __init__(self, megabytes):
        self.megabytes, self.there, self.arrived, self.may = megabytes, False, 0.0, threading.Event()

    def is_there(self):
        return self.there

    def download(self, progress):
        while not self.may.wait(0.01):
            progress(round(self.arrived * 1000), 1000)
        self.there = True

    def remove(self):
        self.there = False


def test_a_download_shows_in_the_settings_on_their_button_and_in_the_menu(app, caplog, monkeypatch):
    english, arabic = PaperSpeech(600), PaperSpeech(200)
    monkeypatch.setattr(packs, "QUIET_MS", 1000)
    interface = Interface(ENGLISH, lambda _: None, speech={"en": english, "ar": arabic})
    window, tray, notes = interface.window, interface.tray, []
    monkeypatch.setattr(tray.icon, "showMessage", lambda title, text, *_: notes.append((title, text)))

    def until(so):
        for _ in range(200):
            if so():
                return
            wait(20)
        raise AssertionError("it doesn't come")

    def row(name):
        return next(i for i in items(window.contentItem()) if i.property("tip") and i.property("name") == name)

    def button(name, text):
        item = next(i for i in items(row(name)) if i.property("text") == text)
        assert item.isVisible()
        item.clicked.emit()

    ring = window.findChild(QQuickItem, "download")
    interface.open_settings()
    wait(900)
    assert window.property("sheet") == "settings"
    assert (tray.download.isVisible(), ring.property("value")) == (False, 0)
    button("Voice: English", "Download")
    english.arrived = 0.5
    until(lambda: row("Voice: English").property("note") == "50 %")
    assert (tray.download.isVisible(), tray.download.text()) == (True, "Downloading voice typing, 50 %")
    assert tray.icon.toolTip() == "Yeddin: downloading voice typing, 50 %"
    assert ring.property("value") == 0.5
    button("Voice: Arabic", "Download")
    until(lambda: tray.download.text().endswith(" 37 %"))  # of both together
    bright = ring.property("color")
    until(lambda: tray.download.text() == "Voice typing waits for a connection, 37 %")  # nothing comes, of neither
    assert tray.icon.toolTip() == "Yeddin: voice typing waits for a connection, 37 %"
    assert row("Voice: English").property("note") == "Waiting"
    assert row("Voice: English").property("tip") == "No connection. It goes on by itself when it is back."
    assert ring.property("color") != bright
    english.arrived = 0.501  # too little for the number, but it goes on
    until(lambda: tray.download.text() == "Downloading voice typing, 37 %")
    assert (row("Voice: English").property("note"), ring.property("color")) == ("50 %", bright)
    assert row("Voice: Arabic").property("note") == "Waiting"
    english.may.set()
    arabic.may.set()
    until(lambda: len(notes) == 2)
    assert ("Voice typing is ready", "Arabic: pinch the microphone on the keyboard, and speak.") in notes
    assert (tray.download.isVisible(), ring.property("value")) == (False, 0)
    button("Voice: Arabic", "Remove")
    assert arabic.there, "it asks once more"
    button("Voice: Arabic", "Remove it?")
    assert (arabic.there, english.there) == (False, True)
    button("Voice: Arabic", "Download")
    interface.close()
    assert [r.message for r in caplog.records if "QML" in r.message] == []


def test_the_edges_follow_the_mode_and_the_capsule_stays_as_long_as_the_camera_runs(interface):
    b, overlay, island = interface.backend, interface.overlay, interface.island
    b._set_phase(Phase.STARTING)
    assert not island.property("wanted")
    b.show(packet(ControlStatus(MOUSE)))
    wait(450)
    color, opacity = overlay.edges.shown
    assert (color.name(), opacity) == ("#7ee6bd", 1.0)
    assert island.property("wanted")
    b.show(packet(ControlStatus(MOUSE, Pose.OPEN_PALM, 0.5, SWIPE)))
    wait(450)
    assert overlay.edges.shown[0].name() == "#ffc979"
    b.show(packet(ControlStatus(SLEEPING)))
    wait(450)
    assert overlay.edges.shown[1] == pytest.approx(0.45)
    b.setOption("overlay", False)
    assert overlay.edges.shown is None
    assert not island.property("wanted")
    b.setOption("overlay", True)
    b.show(packet(ControlStatus(OFF)))
    wait(450)
    assert overlay.edges.shown is None, "no hand is in control"
    assert island.isVisible(), "but the camera runs"
    b._set_phase(Phase.STOPPING)
    wait(450)
    assert not island.isVisible()


def test_the_capsule_comes_up_again_with_every_new_mode_and_the_keyboard_stays_above_it(interface, monkeypatch):
    b, up = interface.backend, []
    monkeypatch.setattr(overlay_module, "float_window", lambda w: up.append(w) if w is interface.island else None)
    monkeypatch.setattr(keyboard_module, "float_window", up.append)
    b._set_phase(Phase.STARTING)
    b.show(packet(ControlStatus(MOUSE)))
    wait(450)
    assert up == [interface.island]
    b.show(packet(ControlStatus(MOUSE, Pose.OPEN_PALM, 0.5, SWIPE)))
    assert up == [interface.island], "the same mode: it would lie over the menus of the taskbar"
    interface.keyboard.toggle()
    wait(450)
    up.clear()
    b.show(packet(ControlStatus(SLEEPING)))
    assert up == [interface.island, interface.keyboard.window]


class PaperVoice:
    """A microphone that gives what the test says, and a detector and a model that take every sound for a word."""

    megabytes, piece = 33, 512

    def is_there(self):
        return True

    def start(self, heard):
        self.say = heard

    def stop(self): ...

    def reset(self): ...

    def close(self): ...

    def read(self, sound):
        return "Hello." if len(sound) > self.piece else float(sound.any())


@pytest.fixture
def spoken(app):
    """The keyboard for a text field in mouse mode, its microphone open, and all that decides about both: only the
    hand and the voice aren't real."""
    speech, typed, rig = PaperVoice(), [], Rig()
    i = Interface(ENGLISH, lambda _: None, speech={"en": speech})
    i.keyboard.model._output = SimpleNamespace(type=typed.append, tap=typed.append, close=lambda: None)
    i.keyboard.model._voice._build = lambda loads, **tells: VoiceTyping(speech, speech, {"en": lambda: speech}, **tells)
    i.backend._worker = SimpleNamespace(set_speaking=rig.ctrl.set_speaking, frame_consumed=lambda: None)
    i.backend._set_phase(Phase.STARTING)
    rig.after = lambda status: i.backend.show(packet(status))
    rig.to_mouse()
    i.keyboard._open()
    i.keyboard.model.press("voice", "")
    wait(50)
    assert (i.keyboard.shown, i.keyboard.model._voice.state) == (True, "listening")
    yield SimpleNamespace(rig=rig, keyboard=i.keyboard, voice=i.keyboard.model._voice, speech=speech, typed=typed)
    i.backend._worker = None
    i.close()


def say(speech, seconds=1.0):
    speech.say(np.full(round(seconds * 16_000), 0.1, np.float32))
    speech.say(np.zeros(16_000, np.float32))


@pytest.mark.parametrize("pose", [None, Pose.OPEN_PALM])
def test_what_is_said_is_written_while_the_hand_is_down_or_rests(spoken, pose):
    for _ in range(3):
        spoken.rig.hold(pose or Pose.NONE, 10, hand=pose is not None)
        say(spoken.speech)
        wait(50)
    assert spoken.typed == ["Hello.", " Hello.", " Hello."]
    assert (spoken.keyboard.shown, spoken.voice.state) == (True, "listening")


def test_after_a_long_silence_the_microphone_closes_and_then_yeddin_sleeps(spoken):
    say(spoken.speech)
    spoken.speech.say(np.zeros(21 * 16_000, np.float32))
    wait(100)
    assert (spoken.typed, spoken.voice.state, spoken.keyboard.shown) == (["Hello."], "off", True)
    assert spoken.rig.gone(0.9).state is MOUSE
    assert spoken.rig.gone(0.3).state is SLEEPING
    assert not spoken.keyboard.shown


# ---------------------------------------------------------------------------------------------------- the files
def test_the_compiled_shaders_match_their_sources():
    assert build_shaders.SUMS.read_text(encoding="utf-8") == build_shaders.digest()
    for source in build_shaders.sources():
        assert source.with_name(source.name + ".qsb").stat().st_size > 0


def test_the_bundled_hands_are_whole():
    path = Path(backend_module.__file__).parent / "assets" / "hands.json"
    for points in json.loads(path.read_text(encoding="utf-8")).values():
        assert np.array(points).shape == (21, 3)


def test_the_zoom_setting_survives(backend, saved):
    backend.setOption("zoom", 2.5)
    assert replace(saved[-1]).camera.zoom == 2.5


def test_the_self_test_reports_a_problem_and_ends(app, tmp_path, monkeypatch):
    from yeddin.ui import self_test

    class Broken:
        def __init__(self, *_: object) -> None:
            logging.getLogger("yeddin").warning("a font is missing")
            self.window = SimpleNamespace(
                grabWindow=lambda: QImage(4, 4, QImage.Format.Format_RGB32), setProperty=lambda *_: None,
                showMinimized=lambda: None, resize=lambda *_: None, findChild=lambda *_: None,
            )  # fmt: skip
            self.keyboard = SimpleNamespace(window=self.window)
            signal = SimpleNamespace(emit=lambda: None)
            self.backend = SimpleNamespace(
                _set_phase=lambda *_: None, show=lambda _: None, optionsChanged=signal, setOption=lambda *_: None,
                _begin_practice=lambda: None, endPractice=lambda: None,
            )  # fmt: skip

        def close(self) -> None:
            pass

    monkeypatch.setattr(self_test, "Interface", Broken)
    monkeypatch.setattr(self_test, "_track", lambda _: None)
    monkeypatch.setattr(self_test, "_check_fonts", lambda: None)
    monkeypatch.setattr(self_test, "_wait", lambda _: None)
    monkeypatch.setattr(self_test, "QApplication", lambda _: app)
    assert self_test.run_self_test(tmp_path) == 1
    assert (tmp_path / "result.txt").read_text(encoding="utf-8") == "a font is missing"


def test_the_self_test_looks_at_both_fonts(interface, caplog, monkeypatch):
    from yeddin.ui import self_test

    self_test._check_fonts()
    assert "font" not in caplog.text
    monkeypatch.setattr(self_test, "_SAMPLES", {"Nobody's": "Open"})
    self_test._check_fonts()
    assert "the font Nobody's isn't right" in caplog.text


def test_the_fonts_are_files_windows_can_open():
    fonts = sorted((Path(backend_module.__file__).parent / "assets" / "fonts").glob("*.ttf"))
    assert len(fonts) == 8
    assert {f.read_bytes()[:4] for f in fonts} == {b"\x00\x01\x00\x00"}, "TrueType, not a renamed web font"
