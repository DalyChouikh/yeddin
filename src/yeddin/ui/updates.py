"""Says when there is a newer Yeddin. Once a day it asks GitHub for the newest release's number, and that is all: it
downloads nothing, and the question says nothing about who asks.

It goes straight to GitHub, not through a proxy the system may name: finding that out can hold the window for seconds on
Windows. Where only a proxy leads outside, there is no news, and nothing else is different.
"""

from __future__ import annotations

import json
import logging
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest

from yeddin.core.version import finished_version, is_newer
from yeddin.ui.backend import Backend, Phase

log = logging.getLogger(__name__)

NEWEST = "https://api.github.com/repos/DalyChouikh/yeddin/releases/latest"
FIRST_LOOK_MS = 5_000  # not while the window is still opening
LOOK_MS = 3_600_000  # whether a day has passed; also how soon it tries again without internet
DAY_S = 24 * 3600
_PATIENCE_MS = 20_000
_LONGEST_ANSWER = 1_000_000  # bytes; it is about 14 000


def _question(address: str) -> QNetworkRequest:
    request = QNetworkRequest(QUrl(address))
    request.setTransferTimeout(_PATIENCE_MS)
    request.setRawHeader(b"Accept", b"application/vnd.github+json")
    # Qt would name the system's language, and keep cookies while Yeddin runs.
    request.setRawHeader(b"Accept-Language", b"en")
    request.setRawHeader(b"User-Agent", b"Yeddin")
    manual = QNetworkRequest.LoadControl.Manual
    request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute, manual)
    request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute, manual)
    return request


class Updates(QObject):
    """By itself it says only that there is a newer version: once for each, and never while the camera is on. Whoever
    asks for it with ``check_now`` gets an answer in any case."""

    found = Signal(str)
    nothing_newer = Signal()
    failed = Signal()
    checking = Signal(bool)  # because it was asked to

    def __init__(self, backend: Backend, address: str = NEWEST) -> None:
        super().__init__(backend)
        self._backend, self._address = backend, address
        self._asked_to = False
        self._on = backend.settings.updates.check
        self._net = QNetworkAccessManager(self)
        self._net.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self._reply: QNetworkReply | None = None
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._look)

    def start(self) -> None:
        if not self._backend.can_update:
            log.info("The Microsoft Store updates this copy; Yeddin doesn't look for new versions")
            return
        self._backend.optionsChanged.connect(self._on_options)
        self._backend.phaseChanged.connect(self._tell_if_quiet)
        self._timer.start(FIRST_LOOK_MS)

    def close(self) -> None:
        self._timer.stop()
        self._drop()

    @Slot()
    def check_now(self) -> None:
        self._asked_to = True
        self.checking.emit(True)
        self._ask()

    @Slot()
    def _look(self) -> None:
        self._timer.start(LOOK_MS)
        self._tell_if_quiet()
        settings = self._backend.settings.updates
        # A clock that was set back must not keep it from asking.
        asked_today = 0 <= time.time() - settings.asked < DAY_S
        if settings.check and not asked_today:
            self._ask()

    def _ask(self) -> None:
        if self._reply is None:
            self._reply = self._net.get(_question(self._address))
            self._reply.finished.connect(self._on_answer)

    @Slot()
    def _on_options(self) -> None:
        before, self._on = self._on, self._backend.settings.updates.check
        if not self._on:
            if not self._asked_to:
                self._drop()
        elif not before and self._timer.interval() == LOOK_MS:  # switched on, and the first look is over
            self._look()

    @Slot()
    def _on_answer(self) -> None:
        reply, self._reply = self._reply, None
        if reply is None:
            return
        reply.deleteLater()
        asked_to, self._asked_to = self._asked_to, False
        if asked_to:
            self.checking.emit(False)
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        newest = _newest_in(bytes(reply.read(_LONGEST_ANSWER).data())) if status == 200 else ""
        if status is None:  # no internet, most likely
            log.info("GitHub can't be reached: %s", reply.errorString())
        else:
            log.info("GitHub answered (%s): the newest version is %s", status, newest or "not said")
        if not newest:  # Only an answer counts for the day: the next look tries again. GitHub refuses more than 60
            if asked_to:  # questions an hour from one internet address, which a whole office may share.
                self.failed.emit()
            return
        self._backend.answered(newest, time.time())
        if not asked_to:
            self._tell_if_quiet()
        elif is_newer(newest, str(self._backend.version)):
            self._say(newest)
        else:
            self.nothing_newer.emit()

    @Slot()
    def _tell_if_quiet(self) -> None:
        version = self._backend.newer_version
        quiet = self._backend.state in (Phase.IDLE, Phase.ERROR)
        if version and quiet and version != self._backend.settings.updates.told:
            self._say(version)

    def _say(self, version: str) -> None:
        self._backend.told(version)
        self.found.emit(version)

    def _drop(self) -> None:
        reply, self._reply = self._reply, None
        if reply is not None:
            reply.abort()
            reply.deleteLater()


def _newest_in(answer: bytes) -> str:
    try:
        release = json.loads(answer)
    except ValueError:
        return ""
    return finished_version(release.get("tag_name")) if isinstance(release, dict) else ""
