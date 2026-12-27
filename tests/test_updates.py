"""Looking for a newer version, against a server of our own in GitHub's place."""

import json
import logging
import os
import sys
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtQuick import QQuickItem
from PySide6.QtWidgets import QApplication

from yeddin.core.settings import InterfaceSettings, Settings, UpdateSettings
from yeddin.core.version import finished_version, is_newer
from yeddin.ui import backend as backend_module
from yeddin.ui.app import Interface, prepare
from yeddin.ui.backend import Backend, Phase
from yeddin.ui.updates import DAY_S, LOOK_MS, NEWEST, Updates, _newest_in

ENGLISH = Settings(interface=InterfaceSettings(language="en"))  # whatever this computer speaks


@pytest.mark.parametrize(
    ("version", "than", "newer"),
    [
        ("1.5.1", "1.5.0", True), ("1.10.0", "1.9.9", True), ("2.0.0", "1.99.99", True),
        ("1.5.0", "1.5.0", False), ("1.4.9", "1.5.0", False), ("1.5.0", "1.5.0-beta.1", True),
        ("1.4.0", "1.5.0-beta.1", False), ("1.5.0-beta.2", "1.5.0", False), ("", "1.5.0", False), ("1.6.0", "?", False),
    ],
)  # fmt: skip
def test_which_version_is_newer(version, than, newer):
    assert is_newer(version, than) is newer


@pytest.mark.parametrize(
    ("tag", "version"),
    [
        ("v1.5.1", "1.5.1"),
        ("1.5.1", "1.5.1"),
        ("v1.6.0-beta.1", ""),
        ("v1.5", ""),
        ("v1.5.1 <b>", ""),
        (None, ""),
        (7, ""),
    ],
)
def test_only_a_plain_number_is_taken_from_a_release(tag, version):
    assert finished_version(tag) == version


@pytest.mark.parametrize("answer", [b"", b"<html>", b"[]", b"{}", b'{"tag_name": 5}', b"\xff\xfe", b'"v9.9.9"'])
def test_an_answer_that_makes_no_sense_is_no_version(answer):
    assert _newest_in(answer) == ""


class GitHub(ThreadingHTTPServer):
    """Answers with the release ``tag``, or with ``status`` alone, and remembers what it was sent."""

    def __init__(self):
        self.asked, self.tag, self.status = [], "v1.6.0", 200
        super().__init__(("127.0.0.1", 0), Answer)
        self.address = f"http://127.0.0.1:{self.server_port}/latest"

    def handle_error(self, *_): ...  # a question that was given up


class Answer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append((self.path, dict(self.headers)))
        if self.path == "/latest" and self.server.status == 301:  # as after the project was renamed
            self.send_response(301)
            self.send_header("Location", "/moved")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps({"tag_name": self.server.tag, "html_url": "https://elsewhere.example"}).encode()
        self.send_response(200 if self.server.status == 301 else self.server.status)
        self.send_header("Set-Cookie", "who=you")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_): ...


@pytest.fixture(scope="module")
def app():
    prepare()
    return QApplication.instance() or QApplication(sys.argv[:1])


@pytest.fixture
def github():
    server = GitHub()
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Rig:
    """Yeddin 1.5.0 without its window. ``look`` is what the timer does."""

    def __init__(self, address, updates=None):
        self.saved, self.told = [], []
        self.backend = Backend(replace(ENGLISH, updates=updates or UpdateSettings()), self.saved.append, "1.5.0")
        self.updates = Updates(self.backend, address)
        self.updates.found.connect(self.told.append)
        self.updates.nothing_newer.connect(lambda: self.told.append("nothing newer"))
        self.updates.failed.connect(lambda: self.told.append("no answer"))
        self.updates.start()

    @property
    def state(self):
        return self.backend.settings.updates

    def look(self):
        self.updates._look()
        self.finish()

    def check_now(self):
        self.updates.check_now()
        self.finish()

    def finish(self):
        end = time.monotonic() + 5
        while self.updates._reply is not None and time.monotonic() < end:
            wait(5)


@pytest.fixture
def rig(app, github):
    made = []

    def make(address=github.address, **updates):
        made.append(Rig(address, UpdateSettings(**updates)))
        return made[-1]

    yield make
    for r in made:
        r.updates.close()


def test_a_newer_version_is_told_once(rig, github):
    r = rig()
    r.look()
    assert r.told == ["1.6.0"]
    assert (r.backend.newer_version, r.backend.options["newer"]) == ("1.6.0", "1.6.0")
    assert r.saved[-1].updates == r.state
    r.look()
    assert len(github.asked) == 1, "once a day is enough"
    again = rig(**{k: getattr(r.state, k) for k in ("asked", "newest", "told")})  # Yeddin is started again
    again.look()
    assert (again.told, len(github.asked)) == ([], 1)
    assert again.backend.newer_version == "1.6.0", "the mark in the window stays"


@pytest.mark.parametrize("tag", ["v1.5.0", "v1.4.0", "v1.6.0-beta.1"])
def test_nothing_is_said_without_a_newer_finished_version(rig, github, tag):
    github.tag = tag
    r = rig()
    r.look()
    assert (r.told, r.backend.newer_version, len(github.asked)) == ([], "", 1)


def test_it_asks_again_the_next_day_and_after_the_clock_was_set_back(rig, github):
    now = time.time()
    for asked, asks in ((now - DAY_S + 60, 0), (now - DAY_S - 1, 1), (now + DAY_S, 1)):
        github.asked.clear()
        rig(asked=asked).look()
        assert len(github.asked) == asks


def test_the_question_says_nothing_about_who_asks(rig, github):
    r = rig()
    r.look()
    r.backend.answered("", 0.0)  # so that it asks once more, now that the server has set a cookie
    r.look()
    for path, headers in github.asked:
        said = {k.lower(): v for k, v in headers.items() if k not in ("Connection", "Accept-Encoding", "Host")}
        assert path == "/latest"
        assert said == {"accept": "application/vnd.github+json", "accept-language": "en", "user-agent": "Yeddin"}
    assert len(github.asked) == 2


def test_switched_off_it_never_asks_and_shows_nothing(rig, github):
    r = rig(check=False, newest="1.6.0")
    r.look()
    assert (r.told, r.backend.newer_version, github.asked) == ([], "", [])
    r.backend.setOption("updates", True)  # but the first look of all is still to come
    assert (r.backend.newer_version, github.asked) == ("1.6.0", [])


def test_switched_on_later_it_asks_at_once(rig, github):
    r = rig(check=False)
    r.look()
    r.backend.setOption("updates", True)
    wait(300)
    assert (r.told, len(github.asked)) == (["1.6.0"], 1)


def test_the_stores_copy_never_asks(rig, github, monkeypatch):
    monkeypatch.setattr(backend_module, "from_store", lambda: True)
    r = rig(newest="1.6.0")
    assert not r.updates._timer.isActive()
    assert (r.backend.options["canUpdate"], r.backend.newer_version) == (False, "")
    interface = Interface(ENGLISH, lambda _: None)
    assert not interface.tray.updates.isVisible()
    interface.close()


def test_the_notification_waits_until_the_camera_is_off(rig):
    r = rig()
    r.backend._set_phase(Phase.LIVE)
    r.look()
    assert (r.told, r.backend.newer_version) == ([], "1.6.0")
    r.backend._set_phase(Phase.STOPPING)
    assert r.told == []
    r.backend._set_phase(Phase.IDLE)
    assert r.told == ["1.6.0"]


def test_without_internet_it_tries_again_within_the_hour(rig, github, caplog):
    r = rig("http://127.0.0.1:9/latest")
    with caplog.at_level(logging.INFO):
        r.look()
    assert (r.state.asked, r.told, r.saved) == (0.0, [], [])
    assert "can't be reached" in caplog.text
    assert (r.updates._timer.isActive(), r.updates._timer.interval()) == (True, LOOK_MS)
    r.updates._address = github.address
    r.look()
    assert r.told == ["1.6.0"]


def test_when_github_refuses_the_next_look_asks_again_and_it_keeps_what_it_knew(rig, github):
    """GitHub answers 60 questions an hour from one internet address, which a whole office may share."""
    github.status = 403
    r = rig(newest="1.5.5", told="1.5.5")
    r.look()
    assert (len(github.asked), r.state.asked, r.backend.newer_version, r.told) == (1, 0.0, "1.5.5", [])
    r.backend.setOption("stays", False)
    r.backend.setOption("updates", True)
    r.finish()
    assert (len(github.asked), r.updates._timer.interval()) == (1, LOOK_MS), "other settings don't make it ask"
    github.status = 200
    r.look()
    r.look()
    assert (len(github.asked), r.told) == (2, ["1.6.0"])


def test_it_follows_the_project_to_another_name(rig, github):
    github.status = 301
    r = rig()
    r.look()
    assert ([path for path, _ in github.asked], r.told) == (["/latest", "/moved"], ["1.6.0"])


def test_closing_in_the_middle_of_a_question_is_safe(rig, github):
    r = rig()
    r.updates._look()
    r.updates.close()
    wait(100)
    assert (r.told, r.state.asked) == ([], 0.0)


def test_asked_to_check_it_answers_whatever_the_answer_is(rig, github):
    """Also today for the second time, with the camera on, and with the daily question switched off."""
    r = rig(asked=time.time(), told="1.6.0", check=False)
    r.backend._set_phase(Phase.LIVE)
    r.check_now()
    github.tag = "v1.5.0"
    r.check_now()
    github.status = 403
    r.check_now()
    r.updates._address = "http://127.0.0.1:9/latest"
    r.check_now()
    assert r.told == ["1.6.0", "nothing newer", "no answer", "no answer"]
    assert (len(github.asked), r.backend.newer_version) == (3, "")


def test_asked_to_check_while_it_already_does_it_asks_once_and_answers(rig, github):
    github.tag = "v1.5.0"
    r = rig()
    said = []
    r.updates.checking.connect(said.append)
    r.updates._look()
    r.updates.check_now()
    r.backend.setOption("updates", False)  # that ends only what nobody asked for
    r.finish()
    assert (len(github.asked), r.told, said) == (1, ["nothing newer"], [True, False])
    r.backend.setOption("updates", True)
    assert r.told == ["nothing newer"], "and by itself it stays silent"


def test_the_address_is_githubs_and_only_the_interface_that_is_started_asks(app):
    assert NEWEST == "https://api.github.com/repos/DalyChouikh/yeddin/releases/latest"
    interface = Interface(ENGLISH, lambda _: None)
    assert not interface.updates._timer.isActive()
    interface.close()


def test_the_window_the_icon_and_the_notification_lead_to_the_download(app, monkeypatch, caplog):
    opened, notes = [], []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    interface = Interface(ENGLISH, lambda _: None, version="1.5.0")
    backend, tray, window = interface.backend, interface.tray, interface.window
    monkeypatch.setattr(tray.icon, "showMessage", lambda title, text, *_: notes.append((title, text)))
    items = window.findChildren(QQuickItem)
    (gear,) = (i for i in items if i.property("news") is not None and i.property("icon") == "settings")
    asked = []
    monkeypatch.setattr(interface.updates, "_ask", lambda: asked.append(tray.updates.isEnabled()))
    assert (tray.updates.text(), gear.property("news")) == ("Check for updates", False)
    tray.updates.trigger()
    assert (asked, tray.updates.text(), tray.updates.isEnabled()) == ([False], "Checking for updates", False)
    interface.updates.checking.emit(False)
    interface.updates.nothing_newer.emit()
    assert (tray.updates.text(), tray.updates.isEnabled()) == ("Check for updates", True)
    assert notes.pop() == ("Yeddin is up to date", "You have version 1.5.0.")
    interface.updates.failed.emit()
    assert notes.pop()[0] == "Couldn't check for updates"

    backend.answered("1.6.0", 1.0)
    assert (tray.updates.text(), gear.property("news")) == ("Get Yeddin 1.6.0", True)
    interface.updates.found.emit("1.6.0")
    assert notes == [("Yeddin 1.6.0 is out", "Click here to get it.")]
    tray._on_note_clicked()
    tray.updates.trigger()
    (link,) = (i for i in items if i.property("text") == "Get 1.6.0")
    next(i for i in link.childItems() if i.property("name") == "Get Yeddin 1.6.0, in the browser").clicked.emit()
    assert opened == ["https://github.com/DalyChouikh/yeddin/releases/latest"] * 3
    tray.note("Something else", "")
    tray._on_note_clicked()
    assert len(opened) == 3, "that one opens the window"

    window.setProperty("sheet", "settings")
    wait(300)
    backend.setOption("updates", False)
    assert (tray.updates.text(), gear.property("news")) == ("Check for updates", False)
    interface.close()
    assert [r.message for r in caplog.records if "QML" in r.message] == []


def test_what_came_of_it_survives_a_restart(tmp_path):
    settings = replace(ENGLISH, updates=UpdateSettings(check=False, asked=5.5, newest="1.6.0", told="1.6.0"))
    settings.save(tmp_path / "settings.json")
    assert Settings.load(tmp_path / "settings.json") == settings
