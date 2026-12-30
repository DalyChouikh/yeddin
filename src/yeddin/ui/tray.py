"""Yeddin's icon beside the clock (in the menu bar on a Mac): how it is reached while its window is closed."""

from __future__ import annotations

import math
import sys
from collections.abc import Callable

from PySide6.QtCore import QObject, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from yeddin import APP_NAME
from yeddin.domain.gestures import Pose
from yeddin.ui.backend import Backend, Phase
from yeddin.ui.hand_shape import draw_hand
from yeddin.ui.items import hand_shapes
from yeddin.ui.language import RIGHT_TO_LEFT, say
from yeddin.ui.packs import Packs

_MAC = sys.platform == "darwin"
_NOTE_MS = 6000


def tray_available() -> bool:
    """Every Windows and Mac has a place for the icon. Some Linux desktops (plain GNOME) have none."""
    return QSystemTrayIcon.isSystemTrayAvailable()


def _menu_bar_icon() -> QIcon:
    """An open hand in one colour, which the Mac's menu bar tints as it needs."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_hand(painter, hand_shapes()[Pose.OPEN_PALM.value], QRectF(4, 4, 56, 56), QColor("black"))
    painter.end()
    icon = QIcon(pixmap)
    icon.setIsMask(True)
    return icon


class Tray(QObject):
    """``open_window`` and ``leave`` are what the menu's first and last lines do. ``open_settings`` shows how a
    download of a speech model stands."""

    checkAsked = Signal()  # for a newer version
    keyboardAsked = Signal()

    def __init__(
        self,
        backend: Backend,
        packs: Packs,
        icon: QIcon,
        *,
        open_window: Callable[[], None],
        open_settings: Callable[[], None],
        leave: Callable[[], None],
    ) -> None:
        super().__init__(backend)
        self._backend, self._packs, self._open_window = backend, packs, open_window
        self._started_here = self._checking = self._keyboard_shown = False
        self.menu = QMenu()
        self.first = self.menu.addAction("", open_window)
        self.menu.setDefaultAction(self.first)
        self.menu.addSeparator()
        self.camera = self.menu.addAction("", self._toggle_camera)
        self.control = self.menu.addAction("")
        self.control.setCheckable(True)
        self.control.triggered.connect(backend.toggle_control)
        self.keyboard = self.menu.addAction("", self.keyboardAsked.emit)
        self.menu.addSeparator()
        self.download = self.menu.addAction("", open_settings)
        self.updates = self.menu.addAction("", self._on_updates)
        self.updates.setVisible(backend.can_update)
        self.last = self.menu.addAction("", leave)

        # Qt draws its texts in the direction of the whole program, which stays left to right for the window's frame.
        self.menu.aboutToShow.connect(lambda: QGuiApplication.setLayoutDirection(self._way))
        self.menu.aboutToHide.connect(lambda: QGuiApplication.setLayoutDirection(Qt.LayoutDirection.LeftToRight))

        self.icon = QSystemTrayIcon(_menu_bar_icon() if _MAC else icon, self)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._on_activated)
        self._on_note = open_window
        self.icon.messageClicked.connect(self._on_note_clicked)
        backend.phaseChanged.connect(self._refresh)
        backend.phaseChanged.connect(self._on_phase)
        backend.enabledChanged.connect(self._refresh)
        backend.optionsChanged.connect(self._refresh)
        packs.changed.connect(self._refresh)
        packs.finished.connect(self._on_download)
        self._refresh()
        self.icon.show()

    def explain(self) -> None:
        """Said the first time the window closes, so nobody looks for it."""
        if not _MAC:  # there, the app stays in the Dock as every app does
            self.note(
                self._say("Yeddin is still running"),
                self._say("Click its icon to open it, or right-click it to quit."),
            )

    @Slot(str)
    def tell_newer(self, version: str) -> None:
        self.note(
            self._say("Yeddin %1 is out", version), self._say("Click here to get it."), self._backend.openDownloads
        )

    @Slot()
    def tell_newest(self) -> None:
        self.note(self._say("Yeddin is up to date"), self._say("You have version %1.", self._backend.version))

    @Slot()
    def tell_no_answer(self) -> None:
        self.note(
            self._say("Couldn't check for updates"),
            self._say("GitHub didn't answer. Click here to look yourself."),
            self._backend.openDownloads,
        )

    @Slot(bool)
    def set_checking(self, checking: bool) -> None:
        self._checking = checking
        self._refresh()

    @Slot(bool)
    def set_keyboard(self, shown: bool) -> None:
        self._keyboard_shown = shown
        self._refresh()

    @Slot(str, str)
    def _on_download(self, languages: str, problem: str) -> None:
        """It took minutes, and the user has long been doing something else."""
        if problem:
            self.note(self._say("Voice typing wasn't downloaded"), self._say(problem))
        else:
            text = "%1: pinch the microphone on the keyboard, and speak."
            self.note(self._say("Voice typing is ready"), self._say(text, say(self._language, languages)))

    @property
    def _language(self) -> str:
        return str(self._backend.language)

    @property
    def _way(self) -> Qt.LayoutDirection:
        return Qt.LayoutDirection.RightToLeft if self._language in RIGHT_TO_LEFT else Qt.LayoutDirection.LeftToRight

    def _say(self, text: str, *values: object) -> str:
        """For the system's own places, which take everything for left to right unless told."""
        said = say(self._language, text, *values)
        return f"\u202b{said}\u202c" if self._language in RIGHT_TO_LEFT else said

    def note(self, title: str, text: str, on_click: Callable[[], None] | None = None) -> None:
        self._on_note = on_click or self._open_window
        self.icon.showMessage(title, text, self.icon.icon(), _NOTE_MS)

    def close(self) -> None:
        self.icon.hide()  # or Windows leaves it there until the mouse passes over it

    @Slot()
    def _refresh(self) -> None:
        phase = self._backend.state
        running = phase not in (Phase.IDLE, Phase.ERROR)
        self.menu.setLayoutDirection(self._way)
        self.first.setText(self._say("Open Yeddin"))
        self.last.setText(self._say("Quit Yeddin"))
        self.control.setText(self._say("Control the computer"))
        self.camera.setText(self._say("Turn the camera off" if running else "Turn the camera on"))
        self.camera.setEnabled(phase is not Phase.STOPPING)
        self.control.setEnabled(phase is Phase.LIVE)
        self.keyboard.setText(self._say("Hide the keyboard" if self._keyboard_shown else "Show the keyboard"))
        self.keyboard.setEnabled(phase is Phase.LIVE)
        share = self._packs.share
        arrived = None if share is None else math.floor(100 * share)
        self.download.setVisible(arrived is not None)
        waiting = bool(self._packs.waiting)
        if arrived is not None:
            self.download.setText(
                self._say("Voice typing waits for a connection, %1 %", arrived) if waiting
                else self._say("Downloading voice typing, %1 %", arrived)
            )  # fmt: skip
        self.control.setChecked(bool(self._backend.enabled))
        newer = self._backend.newer_version
        self.updates.setText(
            self._say("Checking for updates") if self._checking
            else self._say("Get Yeddin %1", newer) if newer else self._say("Check for updates")
        )  # fmt: skip
        self.updates.setEnabled(not self._checking)
        self.icon.setToolTip(
            self._say("Yeddin: voice typing waits for a connection, %1 %", arrived) if waiting
            else self._say("Yeddin: downloading voice typing, %1 %", arrived) if arrived is not None
            else self._say("Yeddin: the camera is on") if running else APP_NAME
        )  # fmt: skip

    @Slot()
    def _on_phase(self) -> None:
        """What goes wrong while the window is closed must not go unseen."""
        phase = self._backend.state
        if phase is Phase.ERROR and self._started_here:
            self._open_window()
        elif phase is Phase.ERROR and not self._backend.shown:
            self.note(APP_NAME, self._say(str(self._backend.message)))
        if phase in (Phase.LIVE, Phase.ERROR, Phase.IDLE):
            self._started_here = False

    @Slot()
    def _on_note_clicked(self) -> None:
        self._on_note()

    @Slot()
    def _on_updates(self) -> None:
        if self._backend.newer_version:
            self._backend.openDownloads()
        else:
            self.checkAsked.emit()

    @Slot()
    def _toggle_camera(self) -> None:
        self._started_here = self._backend.state in (Phase.IDLE, Phase.ERROR)
        self._backend.toggle()

    @Slot(QSystemTrayIcon.ActivationReason)
    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # On a Mac a click opens the menu, and nothing else.
        if not _MAC and reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._open_window()
