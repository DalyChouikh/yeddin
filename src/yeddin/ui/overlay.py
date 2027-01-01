"""On the desktop while the camera runs: a thin coloured edge around every screen and the status capsule in the main
screen's corner (decided 2026-12-09).

- The edge shows the mode at a glance: green in mouse mode, blue in swipe mode, amber while a pose that changes the
  mode is held, dim while asleep. Hidden while control is off.
- The capsule (``qml/Island.qml``) shows the mode and the last action, and opens into the gestures of the mode for
  ``InterfaceSettings.hint_seconds`` after a change. Like the light of a webcam, it is there exactly as long as the
  camera runs, whatever Yeddin's own window does: while that is closed, nothing else shows that a hand is in control.

No window here takes a click or the focus. The edges are four thin windows per screen, painted without the graphics
card, rather than one transparent full-screen window, which Windows would have to blend over the whole desktop.
"""

from __future__ import annotations

import logging
import sys
from typing import override

from PySide6.QtCore import QObject, QRect, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPaintEvent, QRasterWindow, QScreen, QWindow
from PySide6.QtQuick import QQuickWindow

from yeddin.ui.backend import Backend

log = logging.getLogger(__name__)

FLAGS = (
    Qt.WindowType.Tool
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.WindowTransparentForInput
    | Qt.WindowType.WindowDoesNotAcceptFocus
    | Qt.WindowType.NoDropShadowWindowHint
)
if sys.platform == "linux":  # exactly where they are put, over the desktop's own bars too
    FLAGS |= Qt.WindowType.BypassWindowManagerHint


def float_window(window: QWindow) -> None:
    """Keep ``window`` over every other one, whichever app is in front."""
    if sys.platform == "darwin" and QGuiApplication.platformName() == "cocoa":
        from yeddin.infrastructure.mac import float_everywhere

        float_everywhere(int(window.winId()))
    elif sys.platform == "win32" and QGuiApplication.platformName() == "windows":
        from yeddin.infrastructure.win_layers import put_on_top

        put_on_top(int(window.winId()))
    elif sys.platform == "linux":
        window.raise_()


class _Strip(QRasterWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setFlags(FLAGS)
        self._color = QColor()

    def set_color(self, color: QColor) -> None:
        if color != self._color:
            self._color = color
            self.update()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        QPainter(self).fillRect(QRect(0, 0, self.width(), self.height()), self._color)


class ScreenEdges(QObject):
    """Four strips around each screen; follows screens being added, removed or resized."""

    def __init__(self, width: int | float, parent: QObject | None = None) -> None:
        """``width``: in pixels, or as a share of the screen's height."""
        super().__init__(parent)
        self._width = width
        self._strips: dict[QScreen, tuple[_Strip, ...]] = {}
        self._shown: tuple[QColor, float] | None = None
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.screenAdded.connect(self._layout)
            app.screenRemoved.connect(self._forget)

    @property
    def shown(self) -> tuple[QColor, float] | None:
        """The colour and opacity on screen, or None."""
        return self._shown

    def strips(self) -> list[QRasterWindow]:
        return [strip for strips in self._strips.values() for strip in strips]

    def show(self, color: QColor, opacity: float) -> None:
        if (color, opacity) != self._shown:
            appearing, self._shown = self._shown is None, (color, opacity)
            if appearing:
                self._layout()
            for strips in self._strips.values():
                for strip in strips:
                    strip.set_color(color)
                    strip.setOpacity(opacity)

    def hide(self) -> None:
        if self._shown is not None:
            self._shown = None
            for strips in self._strips.values():
                for strip in strips:
                    strip.hide()

    def close(self) -> None:
        self._shown = None
        for screen in list(self._strips):
            self._forget(screen)

    @Slot()
    def _layout(self, *_: object) -> None:
        if self._shown is None:
            return
        color, opacity = self._shown
        for screen in QGuiApplication.screens():
            if screen not in self._strips:
                self._strips[screen] = (_Strip(), _Strip(), _Strip(), _Strip())
                screen.geometryChanged.connect(self._layout)
            g = screen.geometry()
            w = self._width if isinstance(self._width, int) else round(self._width * g.height())
            rects = (
                QRect(g.left(), g.top(), g.width(), w),
                QRect(g.left(), g.bottom() - w + 1, g.width(), w),
                QRect(g.left(), g.top() + w, w, g.height() - 2 * w),
                QRect(g.right() - w + 1, g.top() + w, w, g.height() - 2 * w),
            )
            for strip, rect in zip(self._strips[screen], rects, strict=True):
                strip.setScreen(screen)
                strip.setGeometry(rect)
                strip.set_color(color)
                strip.setOpacity(opacity)
                strip.show()
                float_window(strip)

    @Slot(QScreen)
    def _forget(self, screen: QScreen) -> None:
        for strip in self._strips.pop(screen, ()):
            strip.close()
            strip.deleteLater()


class Overlay(QObject):
    """Shows ``island`` and the edges while the camera runs."""

    raised = Signal()  # the capsule came up over all other windows

    def __init__(self, backend: Backend, island: QQuickWindow) -> None:
        super().__init__(backend)
        self._backend, self._island = backend, island
        self._mode = ""
        self.edges = ScreenEdges(backend.settings.interface.edge_width, self)
        island.setFlags(FLAGS)
        island.visibleChanged.connect(self._on_visible)
        for signal in (
            backend.phaseChanged, backend.optionsChanged, backend.practiceChanged,
            island.edgeChanged, island.edgeOpacityChanged,  # type: ignore[attr-defined]
        ):  # fmt: skip
            signal.connect(self._refresh)
        backend.doing.changed.connect(self._on_doing)
        self._screen: QScreen | None = None
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.primaryScreenChanged.connect(self._follow)
        self._island.widthChanged.connect(self._place)  # with the language
        self._follow(QGuiApplication.primaryScreen())
        self._refresh()

    @Slot(QScreen)
    def _follow(self, screen: QScreen | None) -> None:
        """The main screen can be another one from now on. When a graphics driver starts again, all screens go and new
        ones come, and for a moment there may be none."""
        if screen is None or screen is self._screen:
            return
        if self._screen is not None:
            log.info("The main screen is now %s", screen.name())
        self._screen = screen
        screen.availableGeometryChanged.connect(self._place)
        self._place()

    @Slot()
    def _place(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()  # beside the taskbar
        self._island.setPosition(area.right() - self._island.width() + 1, area.bottom() - self._island.height() + 1)

    @Slot(bool)
    def _on_visible(self, shown: bool) -> None:
        log.info("The capsule is %s", "shown" if shown else "gone")
        if shown:
            self._raise()

    @Slot()
    def _on_doing(self) -> None:
        """With each new mode it comes up again: another program may have put a window over it that stays on top too.
        Not in between, or it would lie over the menus of the taskbar."""
        mode = str(self._backend.doing.property("mode"))
        if mode != self._mode:
            self._mode = mode
            if self._island.isVisible():
                self._raise()

    def _raise(self) -> None:
        float_window(self._island)
        self.raised.emit()

    @Slot()
    def _refresh(self) -> None:
        practising = self._backend.practice is not None  # only inside the window
        on = self._backend.settings.interface.screen_overlay and self._backend.live and not practising
        self._island.setProperty("wanted", on)
        opacity = float(self._island.property("edgeOpacity"))
        if on and opacity > 0.01:
            self.edges.show(QColor(self._island.property("edge")), round(opacity, 2))
        else:
            self.edges.hide()

    @Slot()
    def come_up(self) -> None:
        """Over another window of Yeddin's that has just appeared."""
        for strip in self.edges.strips():
            if strip.isVisible():
                float_window(strip)
        if self._island.isVisible():
            self._raise()

    def close(self) -> None:
        self.edges.close()
        self._island.close()
