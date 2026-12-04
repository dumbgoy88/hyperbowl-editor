"""Screen projection, hit testing, and drag preview for transform handles."""
from dataclasses import dataclass, replace
from math import atan2, cos, degrees, pi, sin
from typing import Callable

import numpy as np
from PySide6.QtCore import QPointF

from ..model.meshes import Instance

AXES = np.identity(3)
COLORS = ("#f47872", "#8ed695", "#6cbbff")
ATTRIBUTES = {"Move": "position", "Rotate": "rotation", "Scale": "scale"}
ProjectPoint = Callable[[np.ndarray], QPointF | None]


def handles(anchor: np.ndarray, size: float, mode: str,
            project: ProjectPoint) -> dict[int, list[QPointF]]:
    result = {}
    for axis in range(3):
        first, second = AXES[(axis + 1) % 3], AXES[(axis + 2) % 3]
        if mode == "Rotate":
            points = [anchor + size * (cos(a) * first + sin(a) * second)
                      for a in np.linspace(0, 2 * pi, 65)]
        else:
            points = [anchor, anchor + AXES[axis] * size]
        pixels = [project(point) for point in points]
        if all(pixel is not None for pixel in pixels):
            result[axis] = pixels
    return result


def hit_test(paths: dict[int, list[QPointF]], cursor: QPointF) -> int | None:
    mouse = np.array((cursor.x(), cursor.y()))
    closest, choice = 9., None
    for axis, points in paths.items():
        for p, q in zip(points, points[1:]):
            a, b = np.array((p.x(), p.y())), np.array((q.x(), q.y()))
            segment = b - a
            length = np.linalg.norm(segment)
            if length < .2:
                continue
            low = .18 if len(points) == 2 else 0
            projection = np.clip(np.dot(mouse - a, segment) / length ** 2, low, 1)
            distance = np.linalg.norm(mouse - a - projection * segment)
            if distance < closest:
                closest, choice = distance, axis
    return choice


@dataclass
class Drag:
    mode: str
    axis: int
    start: QPointF
    anchor: np.ndarray
    size: float
    originals: tuple[Instance, ...]
    preview: dict[str, Instance]

    @property
    def attribute(self) -> str:
        return ATTRIBUTES[self.mode]

    def update(self, mouse: QPointF, project: ProjectPoint, snap: bool, move_step: float = .25) -> None:
        center = project(self.anchor)
        endpoint = project(self.anchor + AXES[self.axis] * self.size)
        if center is None or endpoint is None:
            return
        delta = mouse - self.start
        direction = np.array((endpoint.x() - center.x(), endpoint.y() - center.y()))
        length = np.linalg.norm(direction)
        if self.mode == "Rotate":
            start = self.start - center
            current = mouse - center
            angle = degrees(atan2(current.y(), current.x()) - atan2(start.y(), start.x()))
            amount = (angle + 180) % 360 - 180
            # Project a positive tangent to establish the ring's visible orientation.
            first, second = AXES[(self.axis + 1) % 3], AXES[(self.axis + 2) % 3]
            p = project(self.anchor + first * self.size)
            q = project(self.anchor + second * self.size)
            if p is not None and q is not None:
                a, b = p - center, q - center
                if a.x() * b.y() - a.y() * b.x() < 0:
                    amount *= -1
            step = 15.
        else:
            if length < 3:
                return
            amount = np.dot((delta.x(), delta.y()), direction) / length ** 2
            if self.mode == "Move":
                amount *= self.size
            step = move_step if self.mode == "Move" else .25
        if snap:
            amount = round(amount / step) * step
        self.preview = {}
        for item in self.originals:
            values = list(getattr(item, self.attribute))
            values[self.axis] += amount
            if self.mode == "Scale":
                values[self.axis] = max(.01, values[self.axis])
            self.preview[item.id] = replace(item, **{self.attribute: tuple(values)})
