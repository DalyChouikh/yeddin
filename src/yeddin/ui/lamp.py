"""The edge of the screen lights the room, for who wants that (``InterfaceSettings.lamp``): wide and white, while the
camera sees too little. Each side steps back when the cursor comes near, or nobody could see what lies under it."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QCursor

from yeddin.ui.backend import Backend
from yeddin.ui.overlay import ScreenEdges

_WIDTH = 0.06  # of the screen's height
_TICK_MS, _CLOSER = 25, 0.2  # every so often, it comes this much closer to how bright it should be
_ASIDE = 0.06  # how much stays of a side with the cursor near it


class RoomLight(QObject):
    appeared = Signal()  # over every other window

    def __init__(self, backend: Backend) -> None:
        super().__init__(backend)
        self._backend = backend
        self.edges = ScreenEdges(_WIDTH, self)
        self._tick = QTimer(self, interval=_TICK_MS)
        self._tick.timeout.connect(self._shine)
        for signal in (backend.lampChanged, backend.phaseChanged, backend.optionsChanged, backend.practiceChanged):
            signal.connect(self._refresh)

    @Slot()
    def _refresh(self) -> None:
        if self._backend.lit and self.edges.shown is None:
            self.edges.show(QColor("white"), 0.0)
            self._tick.start()
            self.appeared.emit()

    @Slot()
    def _shine(self) -> None:
        cursor, brightest = QCursor.pos(), 0.0
        for strip in self.edges.strips():
            area = strip.geometry()
            margin = min(area.width(), area.height()) // 2
            near = area.adjusted(-margin, -margin, margin, margin).contains(cursor)
            wanted = 0.0 if not self._backend.lit else _ASIDE if near else 1.0
            now = strip.opacity() + (wanted - strip.opacity()) * _CLOSER
            strip.setOpacity(wanted if abs(wanted - now) < 0.02 else now)
            brightest = max(brightest, strip.opacity())
        if not self._backend.lit and brightest == 0.0:
            self._tick.stop()
            self.edges.hide()

    def close(self) -> None:
        self._tick.stop()
        self.edges.close()
