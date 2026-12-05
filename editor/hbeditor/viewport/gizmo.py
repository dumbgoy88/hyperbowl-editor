"""Screen projection, hit testing, and drag preview for transform handles."""
from dataclasses import dataclass, replace
from math import atan2, cos, degrees, pi, sin
from typing import Callable

import numpy as np
from PySide6.QtCore import QPointF

from ..model.meshes import Instance

AXES = np.identity(3)
COLORS = ("#f47872", "#8ed695", "#6cbbff", "#e6edf3")
UNIFORM = 3  # the Scale gizmo's centre square: scale all three axes together
SQUARE = 9.  # half size of that square, in pixels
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
    centre = project(anchor)
    if mode == "Scale" and centre is not None:
        corners = [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]
        result[UNIFORM] = [centre + QPointF(x * SQUARE, y * SQUARE) for x, y in corners]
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
            low = .18 if len(points) == 2 else 0  # axis lines: leave their start to the centre square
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
    modal: bool = False  # keyboard S: follows the mouse without a button held; click applies, Esc cancels
    factor: float = 1.

    @property
    def attribute(self) -> str:
        return ATTRIBUTES[self.mode]

    def update(self, mouse: QPointF, project: ProjectPoint, snap: bool, move_step: float = .25) -> None:
        center = project(self.anchor)
        if center is None:
            return
        if self.mode == "Scale":
            self.scale(mouse, center, project, snap)
            return
        endpoint = project(self.anchor + AXES[self.axis] * self.size)
        if endpoint is None:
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
            amount = np.dot((delta.x(), delta.y()), direction) / length ** 2 * self.size
            step = move_step
        if snap:
            amount = round(amount / step) * step
        self.preview = {}
        for item in self.originals:
            values = list(getattr(item, self.attribute))
            values[self.axis] += amount
            self.preview[item.id] = replace(item, **{self.attribute: tuple(values)})

    def scale(self, mouse: QPointF, center: QPointF, project: ProjectPoint, snap: bool) -> None:
        """Multiply scale: by the mouse's distance from the centre (keyboard S), along a handle, or by dragging
        the centre square (right/up grows, left/down shrinks)."""
        delta = mouse - self.start
        if self.modal:
            start = max(20., np.hypot(self.start.x() - center.x(), self.start.y() - center.y()))
            factor = np.hypot(mouse.x() - center.x(), mouse.y() - center.y()) / start
        elif self.axis == UNIFORM:
            factor = 2 ** ((delta.x() - delta.y()) / 150)
        else:
            endpoint = project(self.anchor + AXES[self.axis] * self.size)
            if endpoint is None:
                return
            direction = np.array((endpoint.x() - center.x(), endpoint.y() - center.y()))
            length = np.linalg.norm(direction)
            if length < 3:
                return
            factor = 1 + np.dot((delta.x(), delta.y()), direction) / length ** 2
        factor = max(.01, float(factor))
        if snap:
            factor = max(.1, round(factor * 10) / 10)
        self.factor = factor
        self.preview = {}
        for item in self.originals:
            values = list(item.scale)
            for axis in (range(3) if self.axis == UNIFORM else (self.axis,)):
                values[axis] = max(.001, values[axis] * factor)
            self.preview[item.id] = replace(item, scale=tuple(values))
