"""A jointed 3-D hand whose fingers are put exactly as far apart as wanted, and a picture of it, as a webcam's.

The hand is the "generic-hand" of the WebXR Input Profiles (MIT licence): 1,360 points on 25 joints.
``tools/render_hands.py`` makes the pictures from which Yeddin learns to see whether the thumb touches the index.
Lengths are metres, angles degrees.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt
from numba import njit
from photo import smear
from scipy.optimize import minimize

Array = npt.NDArray[Any]

JOINTS = 25
#: The joints of each finger from the wrist on, as the file orders them: metacarpal, phalanges, tip.
CHAINS = ((1, 2, 3, 4), (5, 6, 7, 8, 9), (10, 11, 12, 13, 14), (15, 16, 17, 18, 19), (20, 21, 22, 23, 24))
THUMB, INDEX, MIDDLE, RING, PINKY = range(5)
KNUCKLES = (6, 11, 16, 21)
_TOUCHING, _DEEPEST, _DEEPEST_ELSEWHERE = 0.0008, 0.0032, 0.004
_TYPES = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}
_WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _turn(x: float, y: float, z: float) -> Array:
    """The rotation about x, then y, then z, of a joint's own axes."""
    (cx, cy, cz), (sx, sy, sz) = np.cos([x, y, z]), np.sin([x, y, z])
    return np.array(
        [
            [cy * cz, -cy * sz, sy],
            [sx * sy * cz + cx * sz, -sx * sy * sz + cx * cz, -sx * cy],
            [-cx * sy * cz + sx * sz, cx * sy * sz + sx * cz, cx * cy],
        ]
    )


def _units(v: Array) -> Array:
    return np.asarray(v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9))


@njit(cache=True, fastmath=True)
def _gap(p: Array, q: Array, normals: Array) -> tuple[float, float]:  # pragma: no cover - compiled
    """How far surface ``p`` is from surface ``q``, and how deep it is inside. Both are only points a millimetre or two
    apart, so the distance to the nearest one is measured along that one's normal, sideways only beyond 1.2 mm."""
    nearest, deepest = 9.0, 0.0
    for i in range(len(p)):
        best, k = 9.0, 0
        for j in range(len(q)):
            d = (p[i, 0] - q[j, 0]) ** 2 + (p[i, 1] - q[j, 1]) ** 2 + (p[i, 2] - q[j, 2]) ** 2
            if d < best:
                best, k = d, j
        out = 0.0
        for c in range(3):
            out += (p[i, c] - q[k, c]) * normals[k, c]
        if out < 0:
            if best < 0.012**2:
                deepest, nearest = max(deepest, -out), 0.0
            else:
                nearest = min(nearest, np.sqrt(best))
        else:
            sideways = max(np.sqrt(max(best - out * out, 0.0)) - 0.0012, 0.0)
            nearest = min(nearest, np.sqrt(sideways * sideways + out * out))
    return nearest, deepest


@dataclass(frozen=True)
class Pose:
    joints: Array  # (25, 4, 4): each joint's place
    kind: str
    index_gap: float  # between the ends of the thumb and the index, in palm lengths; 0: they touch


class Hand3D:
    """The hand, with the proportions of the person it was last made (``become``)."""

    def __init__(self, glb: Path) -> None:
        data = glb.read_bytes()
        (length,) = struct.unpack("<I", data[12:16])
        doc, blob = json.loads(data[20 : 20 + length]), data[28 + length :]

        def read(i: int) -> Array:
            a = doc["accessors"][i]
            start = doc["bufferViews"][a["bufferView"]].get("byteOffset", 0) + a.get("byteOffset", 0)
            width = _WIDTHS[a["type"]]
            return np.frombuffer(blob, _TYPES[a["componentType"]], a["count"] * width, start).reshape(-1, width)

        mesh, skin = doc["meshes"][0]["primitives"][0], doc["skins"][0]
        at = mesh["attributes"]
        self.rest, self.normals = read(at["POSITION"]).astype(float), read(at["NORMAL"]).astype(float)
        self.faces = read(mesh["indices"]).reshape(-1, 3).astype(int)
        self._joints, weights = read(at["JOINTS_0"]).astype(int), read(at["WEIGHTS_0"]).astype(float)
        self._weights = weights / weights.sum(axis=1, keepdims=True)
        self._inverse = read(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
        self.frames = np.linalg.inv(self._inverse)  # the joints of the hand at rest
        self._parent = np.zeros(JOINTS, int)
        for chain in CHAINS:
            self._parent[list(chain[1:])] = chain[:-1]
        self._local = [self._inverse[self._parent[i]] @ self.frames[i] if i else self.frames[0] for i in range(JOINTS)]
        self.palm = float(np.linalg.norm(self.frames[11][:3, 3] - self.frames[0][:3, 3]))
        self.joint_of = np.array(
            [np.bincount(j, w, JOINTS).argmax() for j, w in zip(self._joints, self._weights, strict=True)]
        )
        faces = self.joint_of[self.faces]
        self._ends = {
            name: self.faces[np.isin(faces, joints).all(axis=1)]
            for name, joints in {
                "thumb": (3, 4),
                "index": (8, 9),
                "rest": (6, 7, 11, 12, 13, 14, 16, 17, 18, 19),
            }.items()
        }
        self._pads = {THUMB: self._pad(3, 4), INDEX: self._pad(8, 9), MIDDLE: self._pad(13, 14)}
        self._lengths, self._skin = np.ones(JOINTS), self.rest

    def _pad(self, last: int, tip: int) -> Array:
        """The points with which a finger touches: the palm side of its last joint, and its end."""
        inside = self._inverse[last]
        p = self.rest @ inside[:3, :3].T + inside[:3, 3]
        length = -(inside @ self.frames[tip])[2, 3]
        up = (self.normals @ self.frames[last][:3, :3])[:, 1]
        return np.flatnonzero(np.isin(self.joint_of, (last, tip)) & (up < 0.35) & (-p[:, 2] > 0.15 * length))

    def end(self, finger: int) -> Array:
        """The dozen points at the very end of a finger."""
        last = CHAINS[finger][-2]
        skin = np.flatnonzero(self.joint_of == last)
        along = (self.rest[skin] @ self._inverse[last][:3, :3].T + self._inverse[last][:3, 3])[:, 2]
        return np.asarray(skin[np.argsort(along)[:12]])

    # --------------------------------------------------------------------------------------------- posing
    def become(self, rng: np.random.Generator) -> None:
        """Another person: longer or shorter, thicker or thinner fingers."""
        self._lengths = np.ones(JOINTS)
        everywhere = np.exp(rng.normal(0, 0.05))
        for chain in CHAINS:
            self._lengths[list(chain[1:])] = everywhere * np.exp(rng.normal(0, 0.035))
            self._lengths[list(chain[-3:])] *= np.exp(rng.normal(0, 0.03))
        self._skin = self.rest + self.normals * rng.normal(0, 0.0008)

    def place(self, angles: Array) -> Array:
        """The joints for these angles, (25, 3): bending, sideways, twist."""
        joints = np.empty((JOINTS, 4, 4))
        for i, (bend, side, twist) in enumerate(np.radians(angles)):
            local = self._local[i].copy()
            if bend or side or twist:
                local[:3, :3] = local[:3, :3] @ _turn(-bend, side, twist)
            if i:
                local[:3, 3] *= self._lengths[i]
            joints[i] = joints[self._parent[i]] @ local if i else local
        return joints

    def surface(self, joints: Array, which: Array | None = None) -> tuple[Array, Array]:
        """Points of the skin and their normals."""
        w = slice(None) if which is None else which
        moves = joints @ self._inverse
        blend = np.einsum("vk,vkab->vab", self._weights[w], moves[self._joints[w]][:, :, :3])
        points = np.einsum("vab,vb->va", blend[:, :, :3], self._skin[w]) + blend[:, :, 3]
        return points, _units(np.einsum("vab,vb->va", blend[:, :, :3], self.normals[w]))

    def _cloud(self, joints: Array, end: str) -> tuple[Array, Array]:
        """The surface of a finger's end: its corners, and the middles of its triangles and their edges."""
        which, corner = np.unique(self._ends[end], return_inverse=True)
        points, normals = self.surface(joints, which)
        corner = corner.reshape(-1, 3)
        p, n = points[corner], normals[corner]
        edges, edge_normals = (p + np.roll(p, -1, axis=1)) / 2, _units(n + np.roll(n, -1, axis=1))
        return (
            np.concatenate((points, p.mean(axis=1), edges.reshape(-1, 3))),
            np.concatenate((normals, _units(n.mean(axis=1)), edge_normals.reshape(-1, 3))),
        )

    def sample(self, rng: np.random.Generator) -> Pose:
        """A hand of another person in a random pose: mostly thumb and index together or nearly so, the rest pointing,
        open, a fist, or the thumb at the middle finger."""
        while True:
            self.become(rng)
            kind = str(rng.choice(["pinch", "point", "open", "fist", "middle"], p=[0.70, 0.13, 0.04, 0.05, 0.08]))
            joints = self.place(self._angles(kind, rng))
            thumb, index, rest = (self._cloud(joints, end) for end in ("thumb", "index", "rest"))
            gap, deep = _gap(thumb[0], *index)
            deep = max(deep, _gap(index[0], *thumb)[1])
            if deep <= _DEEPEST and _gap(thumb[0], *rest)[1] <= _DEEPEST_ELSEWHERE:
                return Pose(joints, kind, gap / self.palm)

    def _angles(self, kind: str, rng: np.random.Generator) -> Array:
        a = np.zeros((JOINTS, 3))
        shapes, chances = ["folded", "half", "open"], [0.70, 0.17, 0.13]
        if kind == "middle":
            chances = [1 / 3, 1 / 3, 1 / 3]
        others = {"open": "open", "fist": "folded"}.get(kind) or str(rng.choice(shapes, p=chances))
        for finger in (MIDDLE, RING, PINKY):
            _bend(a, finger, others if rng.random() > 0.08 else "half", rng)
        a[1] = rng.normal((12, 0, 0), (14, 14, 10))
        a[2, 0], a[3, 0] = rng.normal(18, 16), rng.normal(18, 20)
        if kind in ("point", "open"):
            _bend(a, INDEX, "open", rng)
        elif kind == "fist":
            _bend(a, INDEX, "folded", rng)
            a[1, 0] += rng.uniform(0, 25)
        else:
            finger = INDEX if kind == "pinch" else MIDDLE
            if kind == "middle":
                _bend(a, INDEX, str(rng.choice(["open", "half"])), rng)
            _set(a, finger, rng.uniform((12, 22, -8), (72, 95, 55)), rng.normal(0, 5))
            if kind == "pinch" and rng.random() < 0.14:  # the middle finger goes along, as many people pinch
                bends = a[[6, 7, 8], 0] + rng.normal((3, 0, 0), (5, 6, 6))
                _set(a, MIDDLE, bends, rng.normal(0, 3))
            touch = rng.random() < 0.45
            apart = rng.uniform(-_TOUCHING, 0.0006) if touch else np.exp(rng.uniform(np.log(0.003), np.log(0.045)))
            a = self._close(a, finger, apart, rng)
        return a

    def _close(self, angles: Array, finger: int, apart: float, rng: np.random.Generator) -> Array:
        """Turn the thumb, and a little the finger, until a point of each pad meets the other's, ``apart`` metres
        away, without leaving what joints can do."""
        points = np.array([rng.choice(self._pads[THUMB]), rng.choice(self._pads[finger])])
        first, second = CHAINS[finger][1:3]
        slant, a = rng.normal(0, 0.2, 3), angles.copy()
        start = angles[[first, second, first], [0, 0, 1]]
        wanted = np.array([*rng.normal((8, 0, 0, 18, 18), (10, 10, 10, 12, 16)), 0, 0, 0])
        low = np.array([-30, -45, -45, -12, -22, -25, -25, -12.0])
        high = np.array([50, 45, 45, 60, 75, 25, 25, 12.0])
        ease = np.array([25, 25, 25, 25, 28, 16, 16, 8.0])

        def put(x: Array) -> None:
            a[1], a[2, 0], a[3, 0] = x[:3], x[3], x[4]
            a[first, 0], a[second, 0], a[first, 1] = start + x[5:]

        def cost(x: Array) -> float:
            put(x)
            (thumb, other), (_, normal) = p = self.surface(self.place(a), points)
            facing = float(p[1][0] @ normal)
            miss = (thumb - other - apart * _units(normal + slant)) / 0.004
            strain, beyond = (x - wanted) / ease, np.maximum(low - x, 0) + np.maximum(x - high, 0)
            return float(miss @ miss + 3 * max(facing + 0.55, 0) ** 2 + 0.12 * strain @ strain + 0.1 * beyond @ beyond)

        put(minimize(cost, wanted, method="Powell", options={"maxfev": 420, "xtol": 0.3, "ftol": 0.02}).x)
        return a


def _set(angles: Array, finger: int, bends: Array, side: float) -> None:
    first, second, third = CHAINS[finger][1:4]
    angles[[first, second, third], 0] = bends
    angles[first, 1] = side


def _bend(angles: Array, finger: int, shape: str, rng: np.random.Generator) -> None:
    spread = -(finger - 2) * rng.normal(2, 2.5)
    if shape == "folded":
        _set(angles, finger, rng.normal((68, 92, 45), (10, 10, 12)), rng.normal(0, 3))
    elif shape == "half":
        _set(angles, finger, rng.normal((45, 55, 28), (14, 16, 14)), spread)
    else:
        _set(angles, finger, rng.normal((8, 12, 6), (12, 10, 6)), spread)


# ------------------------------------------------------------------------------------------------- the picture
@njit(cache=True, fastmath=True)
def _raster(
    corners: Array, faces: Array, values: Array, size: tuple[int, int]
) -> tuple[Array, Array]:  # pragma: no cover - compiled
    """The nearest triangle in every pixel: its depth, and ``values`` between its corners."""
    width, height = size
    xy, z = corners[:, :2], corners[:, 2]
    depth = np.full((height, width), 1e9, np.float32)
    out = np.zeros((height, width, values.shape[1]), np.float32)
    for f in range(len(faces)):
        a, b, c = faces[f]
        x0, y0, x1, y1, x2, y2 = xy[a, 0], xy[a, 1], xy[b, 0], xy[b, 1], xy[c, 0], xy[c, 1]
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue
        left, right = max(int(np.ceil(min(x0, x1, x2))), 0), min(int(np.floor(max(x0, x1, x2))), width - 1)
        top, bottom = max(int(np.ceil(min(y0, y1, y2))), 0), min(int(np.floor(max(y0, y1, y2))), height - 1)
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                u = ((x1 - x) * (y2 - y) - (x2 - x) * (y1 - y)) / area
                v = ((x2 - x) * (y0 - y) - (x0 - x) * (y2 - y)) / area
                w = 1 - u - v
                if u < -1e-6 or v < -1e-6 or w < -1e-6:
                    continue
                here = u * z[a] + v * z[b] + w * z[c]
                if here < depth[y, x]:
                    depth[y, x] = here
                    for k in range(values.shape[1]):
                        out[y, x, k] = u * values[a, k] + v * values[b, k] + w * values[c, k]
    return depth, out


def _about(axis: int, degrees: float) -> Array:
    v = np.zeros(3)
    v[axis] = np.radians(degrees)
    return np.asarray(cv2.Rodrigues(v)[0])


class Camera:
    """Takes 640 x 480 pictures of the hand, the other way round, as Yeddin shows its user."""

    WIDTH, HEIGHT = 640, 480
    _FINE = 2  # the hand is drawn this much larger, then made smaller, for smooth edges

    def __init__(self, hand: Hand3D) -> None:
        self._hand = hand
        joints = hand.joint_of
        self._up = np.einsum("vab,va->vb", hand.frames[joints][:, :3, :3], hand.normals)[:, 1]  # to the hand's back
        self._crease = 1 - hand._weights.max(axis=1)  # skin between two bones
        self._end = np.isin(joints, [j for chain in CHAINS for j in chain[-2:]]).astype(float)
        self._nail = self._nails()
        noise = np.random.default_rng(5)
        self._noise = [noise.normal(0, 1, (520, 680, 3)).astype(np.float32) for _ in range(6)]

    def _nails(self) -> Array:
        nail = np.zeros(len(self._hand.rest))
        for *_, last, tip in CHAINS:
            inside = np.linalg.inv(self._hand.frames[last])
            along = -(self._hand.rest @ inside[:3, :3].T + inside[:3, 3])[:, 2]
            length = np.linalg.norm(self._hand.frames[tip][:3, 3] - self._hand.frames[last][:3, 3])
            there = np.isin(self._hand.joint_of, (last, tip)) & (self._up > 0.45) & (along > 0.35 * length)
            nail[there] = 1
        return nail

    def shoot(self, pose: Pose, behind: Array, rng: np.random.Generator) -> tuple[Array, Array] | None:
        """The picture (BGR), before ``behind``, and where the points of the skin are in it. None: hardly to be seen."""
        points, normals = self._hand.surface(pose.joints)
        turn = _view(rng)
        away, focus = np.exp(rng.uniform(np.log(0.36), np.log(0.85))), rng.uniform(480, 640)
        p, n = (points - points.mean(axis=0)) @ turn.T, normals @ turn.T
        p[:, 2] += away
        p[:, 0] *= -1
        n[:, 0] *= -1
        middle = np.array((self.WIDTH / 2 + rng.uniform(-150, 150), self.HEIGHT / 2 + rng.uniform(-90, 110)))
        xy = p[:, :2] * focus / p[:, 2:] + middle
        low = np.maximum(np.floor(xy.min(axis=0) - 12), 0).astype(int)
        high = np.minimum(np.ceil(xy.max(axis=0) + 12), (self.WIDTH, self.HEIGHT)).astype(int)
        if (high - low).min() < 40:
            return None
        skin = _skin_tone(rng)
        size = int(high[0] - low[0]), int(high[1] - low[1])
        colour, there = self._hand_colours((p, n, xy - low), size, skin, rng)
        image, bright = self._background(behind, rng)
        image = self._arm(image, xy, skin * bright, rng)
        part = image[low[1] : high[1], low[0] : high[0]]
        part[:] = part * (1 - there) + colour * np.float32(
            bright * (np.exp(rng.uniform(0, 0.6)) if rng.random() < 0.3 else 1)
        )
        return self._develop(image, rng), xy

    def _hand_colours(
        self, surface: tuple[Array, Array, Array], size: tuple[int, int], skin: Array, rng: np.random.Generator
    ) -> tuple[Array, Array]:
        """The lit hand (BGR, 0 to 255, black elsewhere), and how much of each pixel it fills. ``surface``: the points
        before the camera, their normals, and where they are in the picture."""
        p, n, xy = surface
        fine = self._FINE
        corners = np.column_stack(((xy + 0.5) * fine - 0.5, p[:, 2]))
        values = np.concatenate((n, self._albedo(skin, rng), p, self._nail[:, None]), axis=1).astype(np.float32)
        depth, out = _raster(corners, self._hand.faces, values, (size[0] * fine, size[1] * fine))
        there = depth < 1e8
        normal, albedo, place, nail = _units(out[..., :3]), out[..., 3:6], out[..., 6:9], out[..., 9]
        light = _units(np.array([rng.normal(0, 0.7), rng.normal(-0.7, 0.6), -abs(rng.normal(0.7, 0.5))]))
        lit = cv2.GaussianBlur(self._sunlit(p, place, light), (0, 0), rng.uniform(0.8, 3) * fine)
        filled = np.where(there, depth, depth[there].max() + 0.03).astype(np.float32)
        open_ = np.ones_like(filled)  # dark in the creases between the fingers
        for radius, much in ((3, 0.7), (8, 0.84)):
            behind = np.clip(filled - cv2.GaussianBlur(filled, (0, 0), radius * fine), 0, 0.012) / 0.012
            open_ *= np.exp(-behind * much)
        sky = 0.5 + 0.5 * np.clip(-normal[..., 1] * 0.6 - normal[..., 2] * 0.7, -1, 1)
        key, around = rng.uniform(0.25, 1.1), rng.uniform(0.45, 0.95)
        half = _units(light - np.array((0, 0, 1.0)))
        shine = np.clip(normal @ half, 0, 1) ** 22 * (rng.uniform(0, 0.22) + 0.12 * nail) * lit
        shade = around * sky * open_ + key * np.clip(normal @ light, 0, 1) * lit * (0.6 + 0.4 * open_)
        rgb = (albedo * shade[..., None] + shine[..., None] * key) * there[..., None] * 255
        small = [cv2.resize(x.astype(np.float32), size, interpolation=cv2.INTER_AREA) for x in (rgb, there)]
        return small[0], small[1][..., None]

    def _albedo(self, skin: Array, rng: np.random.Generator) -> Array:
        a = skin * (1 + np.clip(-self._up, 0, 1)[:, None] * rng.uniform(0, 0.28))  # the palm is lighter
        a = a * (1 + (np.array((0.86, 0.90, 1.06)) - 1) * (self._end * rng.uniform(0.2, 1.6))[:, None])  # fingertips
        a = a * (1 - (self._crease * rng.uniform(0, 0.55))[:, None])
        nail = (skin + np.array((0.62, 0.66, 0.86))) / 2 if rng.random() < 0.9 else rng.random(3)  # or painted
        a = np.where(self._nail[:, None] > 0, nail, a)
        waves = np.sin(self._hand.rest @ rng.normal(0, 60, (3, 4)) + rng.uniform(0, 6, 4)).sum(axis=1)
        return np.asarray(a * (1 + 0.03 * waves[:, None]))

    def _sunlit(self, p: Array, place: Array, light: Array) -> Array:
        """1 where the light reaches the hand, 0 in the shadow of another finger."""
        across = _units(np.cross(light, (0, 1.0, 0.01)))
        axes = np.stack((across, np.cross(light, across)), axis=1)
        flat = p @ axes
        low, scale = flat.min(axis=0), 900.0
        grid = (flat - low) * scale + 3
        shape = grid.max(axis=0).astype(int) + 5
        corners, nothing = np.column_stack((grid, -(p @ light))), np.zeros((len(p), 1), np.float32)
        nearest, _ = _raster(corners, self._hand.faces, nothing, (int(shape[0]), int(shape[1])))
        at = ((place @ axes - low) * scale + 3).astype(np.float32)
        nearest = np.minimum(nearest, 9).astype(np.float32)
        first = cv2.remap(nearest, at[..., 0], at[..., 1], cv2.INTER_NEAREST, borderValue=9.0)
        return np.asarray(first > -(place @ light) - 0.0035, np.float32)

    def _background(self, behind: Array, rng: np.random.Generator) -> tuple[Array, float]:
        """What is behind the hand, and how bright the hand is before it."""
        if rng.random() < 0.25:  # a plain wall
            across = np.linspace(-1, 1, self.WIDTH)[None, :, None] * rng.normal(0, 25)
            down = np.linspace(-1, 1, self.HEIGHT)[:, None, None] * rng.normal(0, 25)
            image = np.broadcast_to(rng.uniform(20, 235) + rng.normal(0, 14, 3) + across + down, (480, 640, 3))
        else:
            image = behind[:, ::-1] if rng.random() < 0.6 else behind
        bright = (np.percentile(image[::8, ::8], 60) + 60) / 170 * np.exp(rng.normal(0, 0.25))
        return image.astype(np.float32), float(np.clip(bright, 0.35, 1.5))

    def _arm(self, image: Array, xy: Array, skin: Array, rng: np.random.Generator) -> Array:
        """A bare or sleeved arm from the wrist on."""
        wrist = xy[self._hand.joint_of == 0].mean(axis=0)
        down = wrist - xy[self._hand.joint_of == 11].mean(axis=0)
        length = float(np.linalg.norm(down)) + 1e-6
        way = down / length + (0, 0.25)
        side, start, end = (
            np.array((-way[1], way[0])) * 0.3 * length,
            wrist + way * 0.15 * length,
            wrist + way * 6 * length,
        )
        corners = np.round([start + side, start - side, end - 1.7 * side, end + 1.7 * side]).astype(int)
        mask = cv2.fillPoly(np.zeros(image.shape[:2], np.float32), [corners], 1.0)
        mask = cv2.GaussianBlur(mask, (0, 0), 1.0)[..., None]
        sleeve = (rng.uniform(10, 200) + rng.normal(0, 20, 3)).clip(0, 255)
        colour = skin * 255 * 0.7 if rng.random() < 0.5 else sleeve * float(skin.mean() / 0.6)
        return np.asarray(image * (1 - mask) + mask * colour, np.float32)

    def _develop(self, image: Array, rng: np.random.Generator) -> Array:
        """What a webcam makes of it: a soft lens, a moving hand, white balance, noise, sharpening, JPEG."""
        if rng.random() < 0.5:
            image = cv2.GaussianBlur(image, (0, 0), rng.uniform(0.4, 1.6))
        if rng.random() < 0.25:
            image = cv2.filter2D(image, -1, smear(int(rng.integers(3, 10)), rng.uniform(0, 180)))
        image = image * np.exp(rng.normal(0, 0.07, 3)).astype(np.float32) / np.float32(255)
        image = np.clip(image, 0, 1) ** np.float32(np.exp(rng.normal(0, 0.2))) * np.float32(255)
        y, x = rng.integers(0, 40, 2)
        noise = self._noise[rng.integers(6)][y : y + self.HEIGHT, x : x + self.WIDTH]
        image = image + cv2.GaussianBlur(noise, (0, 0), rng.uniform(0.3, 0.9)) * np.float32(rng.uniform(1, 9))
        if rng.random() < 0.5:
            soft = cv2.GaussianBlur(image, (0, 0), rng.uniform(0.8, 2.0))
            image = image + np.float32(rng.uniform(0.3, 1.4)) * (image - soft)
        quality = [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(50, 96))]
        packed = cv2.imencode(".jpg", np.clip(image, 0, 255).astype(np.uint8), quality)[1]
        return np.asarray(cv2.imdecode(packed, cv2.IMREAD_COLOR))


def _view(rng: np.random.Generator) -> Array:
    """How the hand is turned to the camera: half of the time its palm, else any side, at times its back."""
    to_camera = np.array([[0, 0, -1.0], [0, 1, 0], [1, 0, 0]])  # at rest the fingers point to -y, the palm to -x
    which = rng.random()
    yaw = rng.normal(0, 28) if which < 0.5 else rng.uniform(-95, 95) if which < 0.88 else 180 + rng.normal(0, 40)
    return _about(2, rng.normal(0, 22)) @ _about(0, rng.normal(0, 24)) @ _about(1, yaw) @ to_camera


def _skin_tone(rng: np.random.Generator) -> Array:
    """BGR, 0 to 1, from dark to light."""
    dark, middle, light = np.array((62, 82, 130.0)), np.array((105, 138, 192.0)), np.array((172, 192, 232.0))
    t = 2 * rng.random()
    tone = dark + (middle - dark) * t if t < 1 else middle + (light - middle) * (t - 1)
    return np.asarray((tone + rng.normal(0, 8, 3) + (0, rng.normal(0, 6), 0)).clip(20, 250) / 255)
