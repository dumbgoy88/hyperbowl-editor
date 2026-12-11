"""Perspective camera and Y-up transform math."""
from dataclasses import dataclass, field
from math import cos, radians, sin, tan

import numpy as np

from ..model.meshes import Instance

FOV = 44.


def unit(vector: np.ndarray) -> np.ndarray:
    length = np.linalg.norm(vector)
    return vector / length if length else vector


def parse_pose(raw):
    target, yaw, pitch, distance = raw
    values = np.asarray([*target, yaw, pitch, distance], dtype=float)
    if values.shape != (6,) or not np.isfinite(values).all() or abs(values[4]) >= 90 or values[5] <= 0:
        raise ValueError("Invalid camera pose")
    return (tuple(values[:3]), *values[3:])


@dataclass
class Camera:
    target: np.ndarray = field(default_factory=lambda: np.array([0., 0., -.7]))
    yaw: float = 32.
    pitch: float = 32.
    distance: float = 21.
    far: float = 10000.   # raised to fit the open stage (Viewport.refresh)

    @property
    def basis(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        yaw, tilt = radians(self.yaw), radians(self.pitch)
        back = np.array([sin(yaw) * cos(tilt), sin(tilt), cos(yaw) * cos(tilt)])
        right = unit(np.cross((0, 1, 0), back))
        return right, np.cross(back, right), back

    @property
    def eye(self) -> np.ndarray:
        return self.target + self.basis[2] * self.distance

    def matrix(self, aspect: float) -> np.ndarray:
        right, up, back = self.basis
        view = np.identity(4)
        view[:3, :3] = (right, up, back)
        view[:3, 3] = -view[:3, :3] @ self.eye
        f = 1 / tan(radians(FOV / 2))
        # near scales with distance so depth precision holds from pin scale to whole-stage views
        near, far = float(np.clip(self.distance * .002, .01, 2.)), max(self.far, self.distance * 4)
        perspective = np.array([
            [f / aspect, 0, 0, 0], [0, f, 0, 0],
            [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)],
            [0, 0, -1, 0],
        ])
        return perspective @ view

    def pose(self):
        return (tuple(self.target), self.yaw, self.pitch, self.distance)

    def restore_pose(self, raw):
        target, self.yaw, self.pitch, self.distance = parse_pose(raw)
        self.target = np.array(target)

    def set_view(self, view: str) -> None:
        if view == "opposite":
            self.yaw = (self.yaw + 180.) % 360.
        else:
            self.yaw, self.pitch = {"top": (0., 89.9), "front": (0., 0.), "side": (90., 0.)}[view]

    def turn(self, dx: float, dy: float, fly: bool = False) -> None:
        eye = self.eye if fly else None
        self.yaw = (self.yaw - dx * .28) % 360
        self.pitch = float(np.clip(self.pitch + dy * .28, -89.9, 89.9))
        if eye is not None:
            self.target = eye - self.basis[2] * self.distance

    def pan(self, dx: float, dy: float, height: int) -> None:
        right, up, _ = self.basis
        scale = (2 * self.distance * tan(radians(FOV / 2))) / max(1, height)
        self.target += (dy * up - dx * right) * scale


def transform(instance: Instance) -> np.ndarray:
    x, y, z = map(radians, instance.rotation)
    rx = np.array([[1, 0, 0], [0, cos(x), -sin(x)], [0, sin(x), cos(x)]])
    ry = np.array([[cos(y), 0, sin(y)], [0, 1, 0], [-sin(y), 0, cos(y)]])
    rz = np.array([[cos(z), -sin(z), 0], [sin(z), cos(z), 0], [0, 0, 1]])
    matrix = np.identity(4)
    matrix[:3, :3] = rz @ ry @ rx @ np.diag(instance.scale)
    matrix[:3, 3] = instance.position
    return matrix
