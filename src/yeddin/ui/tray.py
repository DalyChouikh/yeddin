"""Yeddin's icon beside the clock (in the menu bar on a Mac): how it is reached while its window is closed."""

from __future__ import annotations

import math
import sys
from collections.abc import Callable

from PySide6.QtCore import QObject, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from yeddin import APP_NAME
from yeddin.domain.gestures import Pose
from yeddin.ui.backend import Backend, Phase
from yeddin.ui.hand_shape import draw_hand
from yeddin.ui.items import hand_shapes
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
        first = self.menu.addAction(f"Open {APP_NAME}", open_window)
        self.menu.setDefaultAction(first)
        self.menu.addSeparator()
        self.camera = self.menu.addAction("", self._toggle_camera)
        self.control = self.menu.addAction("Control the computer")
        self.control.setCheckable(True)
        self.control.triggered.connect(backend.toggle_control)
        self.keyboard = self.menu.addAction("", self.keyboardAsked.emit)
        self.menu.addSeparator()
        self.download = self.menu.addAction("", open_settings)
        self.updates = self.menu.addAction("", self._on_updates)
        self.updates.setVisible(backend.can_update)
        self.menu.addAction(f"Quit {APP_NAME}", leave)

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
            self.note(f"{APP_NAME} is still running", "Click its icon to open it, or right-click it to quit.")

    @Slot(str)
    def tell_newer(self, version: str) -> None:
        self.note(f"{APP_NAME} {version} is out", "Click here to get it.", self._backend.openDownloads)

    @Slot()
    def tell_newest(self) -> None:
        self.note(f"{APP_NAME} is up to date", f"You have version {self._backend.version}.")

    @Slot()
    def tell_no_answer(self) -> None:
        self.note(
            "Couldn't check for updates",
            "GitHub didn't answer. Click here to look yourself.",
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
            self.note("Voice typing wasn't downloaded", f"{problem}. What has arrived is kept.")
        else:
            self.note("Voice typing is ready", f"{languages}: pinch the microphone on the keyboard, and speak.")

    def note(self, title: str, text: str, on_click: Callable[[], None] | None = None) -> None:
        self._on_note = on_click or self._open_window
        self.icon.showMessage(title, text, self.icon.icon(), _NOTE_MS)

    def close(self) -> None:
        self.icon.hide()  # or Windows leaves it there until the mouse passes over it

    @Slot()
    def _refresh(self) -> None:
        phase = self._backend.state
        running = phase not in (Phase.IDLE, Phase.ERROR)
        self.camera.setText("Turn the camera off" if running else "Turn the camera on")
        self.camera.setEnabled(phase is not Phase.STOPPING)
        self.control.setEnabled(phase is Phase.LIVE)
        self.keyboard.setText("Hide the keyboard" if self._keyboard_shown else "Show the keyboard")
        self.keyboard.setEnabled(phase is Phase.LIVE)
        share = self._packs.share
        download = "" if share is None else f"voice typing, {math.floor(100 * share)} %"
        self.download.setText(f"Downloading {download}")
        self.download.setVisible(bool(download))
        self.control.setChecked(bool(self._backend.enabled))
        newer = self._backend.newer_version
        self.updates.setText(
            "Checking for updates" if self._checking else f"Get {APP_NAME} {newer}" if newer else "Check for updates"
        )
        self.updates.setEnabled(not self._checking)
        hint = f"downloading {download}" if download else "the camera is on" if running else ""
        self.icon.setToolTip(f"{APP_NAME}: {hint}" if hint else APP_NAME)

    @Slot()
    def _on_phase(self) -> None:
        """What goes wrong while the window is closed must not go unseen."""
        phase = self._backend.state
        if phase is Phase.ERROR and self._started_here:
            self._open_window()
        elif phase is Phase.ERROR and not self._backend.shown:
            self.note(APP_NAME, str(self._backend.message))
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
