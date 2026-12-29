"""The drawn hand that shows a movement: a flick, or a fingertip that follows the dot.

Somebody who sees a stiff hand slide to and fro does just that. In real flicks (524 of two people) most of the way up
and down is the index finger swinging from its knuckle, and about half of the way to a side; the hand itself only helps.
The turns below are drawn after those, a little clearer.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import override

import numpy as np
import numpy.typing as npt
from PySide6.QtCore import Property, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickItem, QQuickPaintedItem

from yeddin.domain.hand import Landmark
from yeddin.ui.hand_shape import draw_hand
from yeddin.ui.items import hand_shapes

QML_IMPORT_NAME = "YeddinRecorder"
QML_IMPORT_MAJOR_VERSION = 1

Shape = npt.NDArray[np.float64]
FOLLOW = "follow"
_INDEX = (Landmark.INDEX_MCP, Landmark.INDEX_PIP, Landmark.INDEX_DIP, Landmark.INDEX_TIP)
_TIP = Landmark.INDEX_TIP


@dataclass(frozen=True, slots=True)
class _Held:
    """A right hand at one end of a flick. Turns in degrees, clockwise from pointing up; places in palm lengths."""

    palm: float
    finger: tuple[float, float, float]  # its three bones
    wrist: tuple[float, float]


_LOW = _Held(-14, (-92, -122, -138), (0.0, 0.2))
_HIGH = _Held(-4, (-24, -18, -16), (0.0, -0.2))
_LEFT = _Held(-14, (-46, -56, -62), (-0.46, 0.0))
_RIGHT = _Held(16, (16, 20, 22), (0.46, 0.0))
#: From where to where.
_FLICKS = {"up": (_LOW, _HIGH), "down": (_HIGH, _LOW), "left": (_RIGHT, _LEFT), "right": (_LEFT, _RIGHT)}
_OTHER_WAY = {"left": "right", "right": "left"}
_LATER = 0.18  # of the way: the finger comes after the hand
_TRAIL = 0.7  # of the way, behind the fingertip

#: Where the dot goes, one after the other and round again.
DOTS = np.array([(-0.5, 0.42), (0.52, -0.34), (0.3, 0.5), (-0.42, -0.4)])
_DOTS_AT = np.array((-0.36, -0.94))  # the middle of them; the hand hangs below it


def _turned(points: Shape, degrees: float) -> Shape:
    a = np.radians(degrees)
    turn = np.array(((np.cos(a), -np.sin(a)), (np.sin(a), np.cos(a))))
    return np.asarray(points @ turn.T)


def flick(way: str, at: float) -> Shape:
    """The hand at ``at`` of its way, from 0 to 1: (21, 3) in palm lengths, as ``hand_shapes``."""
    begin, end = _FLICKS[way]
    late = max(0.0, (at - _LATER) / (1 - _LATER))
    shape = hand_shapes()["point"].astype(np.float64)
    finger = [shape[b, :2] - shape[a, :2] for a, b in pairwise(_INDEX)]
    shape[:, :2] = _turned(shape[:, :2], begin.palm + (end.palm - begin.palm) * at)
    for bone, joint, first, last in zip(finger, _INDEX[1:], begin.finger, end.finger, strict=True):
        long, turn = np.hypot(*bone), np.radians(first + (last - first) * late)
        shape[joint, :2] = shape[joint - 1, :2] + long * np.array((np.sin(turn), -np.cos(turn)))
    shape[:, :2] += np.array(begin.wrist) + (np.array(end.wrist) - begin.wrist) * at
    return shape


@cache
def _middle(way: str) -> tuple[float, float]:
    """Of everything the flick passes through."""
    all_of_it = np.concatenate([flick(way, at)[:, :2] for at in np.linspace(0, 1, 9)])
    x, y = (all_of_it.min(axis=0) + all_of_it.max(axis=0)) / 2
    return float(x), float(y)


def _place(at: float) -> Shape:
    """Of the dot, or of the fingertip that is after it, ``at`` dots from the first."""
    first = int(at)
    here, there = DOTS[first % len(DOTS)], DOTS[(first + 1) % len(DOTS)]
    return np.asarray(here + (there - here) * (at - first))


@QmlElement
class MovingHand(QQuickPaintedItem):
    """``motion``: up, down, left, right or follow. ``at``: how far the hand is, of a flick from 0 to 1, or in dots."""

    changed = Signal()

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        self._motion = ""
        self._at = self._dot = self._trail = self._palm = 0.0
        self._left = False
        self._colour, self._accent = QColor("white"), QColor("white")
        self.changed.connect(self.update)

    def _set(self, name: str, value: object) -> None:
        if getattr(self, name) != value:
            setattr(self, name, value)
            self.changed.emit()

    motion = Property(str, lambda s: s._motion, lambda s, v: s._set("_motion", v), notify=changed)
    at = Property(float, lambda s: s._at, lambda s, v: s._set("_at", v), notify=changed)
    dot = Property(float, lambda s: s._dot, lambda s, v: s._set("_dot", v), notify=changed)  # as ``at``, but ahead
    trail = Property(float, lambda s: s._trail, lambda s, v: s._set("_trail", v), notify=changed)  # how clear, 0 to 1
    palm = Property(float, lambda s: s._palm, lambda s, v: s._set("_palm", v), notify=changed)  # its length in pixels
    leftHand = Property(bool, lambda s: s._left, lambda s, v: s._set("_left", v), notify=changed)
    color = Property(QColor, lambda s: s._colour, lambda s, v: s._set("_colour", v), notify=changed)
    accent = Property(QColor, lambda s: s._accent, lambda s, v: s._set("_accent", v), notify=changed)

    @override
    def paint(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        if self._left:
            painter.scale(-1, 1)
        if self._motion == FOLLOW:
            self._follow(painter)
        elif self._motion in _FLICKS:
            self._flick(painter, _OTHER_WAY.get(self._motion, self._motion) if self._left else self._motion)

    def _draw(self, painter: QPainter, shape: Shape) -> None:
        """Where it is, not in the middle, as ``draw_hand`` would."""
        middle = (shape[:, :2].min(axis=0) + shape[:, :2].max(axis=0)) / 2 * self._palm
        box = QRectF(middle[0] - 1, middle[1] - 1, 2, 2)
        draw_hand(painter, shape.astype(np.float32), box, self._colour, scale=self._palm)

    def _flick(self, painter: QPainter, way: str) -> None:
        middle = np.array((*_middle(way), 0.0))
        self._draw(painter, flick(way, self._at) - middle)
        if self._trail > 0 and self._at > 0:
            behind = np.linspace(max(0.0, self._at - _TRAIL), self._at, 24)
            self._streak(painter, [(flick(way, at) - middle)[_TIP, :2] * self._palm for at in behind])

    def _streak(self, painter: QPainter, path: Sequence[Shape]) -> None:
        """Under the hand, wider and clearer towards the fingertip."""
        at = np.array(path)
        along = np.gradient(at, axis=0)
        across = np.stack([-along[:, 1], along[:, 0]], axis=1) / np.maximum(np.hypot(*along.T), 1e-6)[:, None]
        half = self._palm * np.linspace(0.02, 0.125, len(at))[:, None]
        outline = np.concatenate([at + across * half, (at - across * half)[::-1]])
        fades = QLinearGradient(QPointF(*at[0]), QPointF(*at[-1]))
        for where, clear in ((0.0, 0.0), (1.0, 0.8 * self._trail)):
            colour = QColor(self._accent)
            colour.setAlphaF(clear)
            fades.setColorAt(where, colour)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fades)
        painter.drawPolygon(QPolygonF([QPointF(*point) for point in outline]))

    def _follow(self, painter: QPainter) -> None:
        shape = hand_shapes()["point"].astype(np.float64)
        shape[:, :2] += _place(self._at) + _DOTS_AT - shape[_TIP, :2]
        self._draw(painter, shape)
        dot, size = QPointF(*((_place(self._dot) + _DOTS_AT) * self._palm)), 0.36 * self._palm
        inside = QColor(self._accent)
        inside.setAlphaF(0.4)
        painter.setPen(QPen(self._accent, max(2.0, 0.06 * self._palm)))
        painter.setBrush(inside)
        painter.drawEllipse(dot, size, size)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._colour)
        painter.drawEllipse(dot, size * 0.3, size * 0.3)
