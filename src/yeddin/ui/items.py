"""Qt Quick items painted in Python: the camera's frames, the tracked hand over them, and the hand glyphs."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, override

import numpy as np
from PySide6.QtCore import Property, QObject, QPointF, QRectF, QSizeF, Qt, Signal, Slot
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickItem, QQuickPaintedItem

from yeddin.domain.hand import HAND_CONNECTIONS, FloatArray, Landmark
from yeddin.ui.hand_shape import draw_hand

if TYPE_CHECKING:
    from yeddin.ui.backend import Backend

QML_IMPORT_NAME = "Yeddin"
QML_IMPORT_MAJOR_VERSION = 1

_TIPS = (Landmark.THUMB_TIP, Landmark.INDEX_TIP, Landmark.MIDDLE_TIP, Landmark.RING_TIP, Landmark.PINKY_TIP)
RESTING = "relaxed"


@cache
def hand_shapes() -> dict[str, FloatArray]:
    """The hand of each pose, as the tracker saw a real one: (21, 3) in palm lengths, a right hand facing the camera."""
    text = (Path(__file__).parent / "assets" / "hands.json").read_text(encoding="utf-8")
    return {name: np.array(points, np.float32) for name, points in json.loads(text).items()}


class _Fed(QQuickPaintedItem):
    """An item that shows something of the latest camera frame."""

    feedChanged = Signal()

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        self._feed: Backend | None = None

    def _get_feed(self) -> QObject | None:
        return self._feed

    def _set_feed(self, feed: Backend | None) -> None:
        if feed is self._feed:
            return
        if self._feed is not None:
            self._feed.frameChanged.disconnect(self._on_frame)
        self._feed = feed
        if feed is not None:
            feed.frameChanged.connect(self._on_frame)
        self.feedChanged.emit()

    feed = Property(QObject, _get_feed, _set_feed, notify=feedChanged)

    @Slot()
    def _on_frame(self) -> None:
        self.update()


@QmlElement
class CameraFrame(_Fed):
    """The camera's image at its own size, one pixel for one: the graphics card does the scaling."""

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        self.setOpaquePainting(True)

    @Slot()
    @override
    def _on_frame(self) -> None:
        image = self._feed.image if self._feed is not None else None
        if image is not None:
            self.setSize(QSizeF(image.size()))
        self.update()

    @override
    def paint(self, painter: QPainter) -> None:
        image = self._feed.image if self._feed is not None else None
        if image is None:
            painter.fillRect(self.boundingRect(), Qt.GlobalColor.black)
        else:
            painter.drawImage(self.boundingRect(), image)


@QmlElement
class HandLines(_Fed):
    """The tracked hands, drawn over the camera's image (this item covers exactly the image)."""

    accentChanged = Signal()

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        self._accent = QColor("white")
        self.setAntialiasing(True)

    def _get_accent(self) -> QColor:
        return self._accent

    def _set_accent(self, color: QColor) -> None:
        if color != self._accent:
            self._accent = color
            self.accentChanged.emit()
            self.update()

    accent = Property(QColor, _get_accent, _set_accent, notify=accentChanged)

    @override
    def paint(self, painter: QPainter) -> None:
        if self._feed is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        unit = h / 720
        for hand in self._feed.hands:
            at = [QPointF(float(x) * w, float(y) * h) for x, y in hand.landmarks[:, :2]]
            for width, color in ((7.0, QColor(0, 0, 0, 46)), (2.6, QColor(255, 255, 255, 225))):
                painter.setPen(QPen(color, width * unit, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                for a, b in HAND_CONNECTIONS:
                    painter.drawLine(at[a], at[b])
            painter.setPen(Qt.PenStyle.NoPen)
            halo = QColor(self._accent)
            halo.setAlpha(70)
            for tip in _TIPS:
                painter.setBrush(halo)
                painter.drawEllipse(at[tip], 11 * unit, 11 * unit)
                painter.setBrush(self._accent)
                painter.drawEllipse(at[tip], 5 * unit, 5 * unit)


@QmlElement
class PaintedHand(QQuickPaintedItem):
    """A hand making ``pose``. After ``pose`` changes, ``morph`` going from 0 to 1 bends the old one into the new."""

    poseChanged = Signal()
    morphChanged = Signal()
    colorChanged = Signal()
    palmChanged = Signal()

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        self._pose = RESTING
        self._from = self._to = hand_shapes()[RESTING]
        self._morph = 1.0
        self._color = QColor("white")
        self._palm = 0.0

    def _get_pose(self) -> str:
        return self._pose

    def _set_pose(self, pose: str) -> None:
        shape = hand_shapes().get(pose)
        if pose == self._pose or shape is None:
            return
        self._from = self._shape()
        self._to, self._pose, self._morph = shape, pose, 0.0
        self.poseChanged.emit()

    def bend(self, before: FloatArray, after: FloatArray, morph: float) -> None:
        """Show a hand on its way from one shape to another, whatever ``pose`` says (for tools/make_demo.py)."""
        self._from, self._to, self._morph = before, after, morph
        self.update()

    def _get_morph(self) -> float:
        return self._morph

    def _set_morph(self, morph: float) -> None:
        if morph != self._morph:
            self._morph = morph
            self.morphChanged.emit()
            self.update()

    def _get_color(self) -> QColor:
        return self._color

    def _set_color(self, color: QColor) -> None:
        if color != self._color:
            self._color = color
            self.colorChanged.emit()
            self.update()

    def _get_palm(self) -> float:
        return self._palm

    def _set_palm(self, palm: float) -> None:
        if palm != self._palm:
            self._palm = palm
            self.palmChanged.emit()
            self.update()

    pose = Property(str, _get_pose, _set_pose, notify=poseChanged)
    morph = Property(float, _get_morph, _set_morph, notify=morphChanged)
    color = Property(QColor, _get_color, _set_color, notify=colorChanged)
    #: pixels per palm length; 0 makes the hand as large as the item allows
    palm = Property(float, _get_palm, _set_palm, notify=palmChanged)

    def _shape(self) -> FloatArray:
        if self._morph >= 1.0:
            return self._to
        return np.asarray(self._from + (self._to - self._from) * self._morph, np.float32)

    @override
    def paint(self, painter: QPainter) -> None:
        box = QRectF(0, 0, self.width(), self.height())
        draw_hand(painter, self._shape(), box, self._color, scale=self._palm or None)


@QmlElement
class SpotHole(QQuickPaintedItem):
    """A square of one colour with a round hole that has a soft edge."""

    shadeChanged = Signal()

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        self._shade = QColor("black")

    def _get_shade(self) -> QColor:
        return self._shade

    def _set_shade(self, shade: QColor) -> None:
        if shade != self._shade:
            self._shade = shade
            self.shadeChanged.emit()
            self.update()

    shade = Property(QColor, _get_shade, _set_shade, notify=shadeChanged)

    @override
    def paint(self, painter: QPainter) -> None:
        box = QRectF(0, 0, self.width(), self.height())
        light = QRadialGradient(box.center(), box.width() / 2)
        color, full = QColor(self._shade), self._shade.alphaF()
        for at, share in ((0.0, 0.0), (0.82, 0.0), (0.88, 0.2), (0.94, 0.8), (1.0, 1.0)):
            color.setAlphaF(full * share)
            light.setColorAt(at, color)
        painter.fillRect(box, light)
