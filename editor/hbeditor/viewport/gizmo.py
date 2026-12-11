"""Screen projection, hit testing, and drag preview for transform handles."""
from dataclasses import dataclass, field, replace
from math import atan2, cos, degrees, pi, sin
from typing import Callable

import numpy as np
from PySide6.QtCore import QPointF

from ..model.meshes import Instance
from ..model.native_nodes import pose_matrix

AXES = np.identity(3)
COLORS = ("#f47872", "#8ed695", "#6cbbff", "#e6edf3")
UNIFORM = 3  # the Scale gizmo's centre square: scale all three axes together
SQUARE = 9.  # half size of that square, in pixels
# Scale handles between two axes (scale both together), keyed like the axes; each is drawn in the colour of
# the axis it leaves out (the X-Y square is blue, as in Blender).
PLANES = {4: (0, 1), 5: (1, 2), 6: (0, 2)}
SCALED = {0: (0,), 1: (1,), 2: (2,), UNIFORM: (0, 1, 2), **PLANES}
PLANE_SPAN = (.32, .52)  # where a plane square sits along its two axes (fraction of the handle length)


def handle_color(axis: int) -> str:
    """Colour of a handle: an axis's own, or for a plane the colour of the axis it leaves out."""
    if axis in PLANES:
        return COLORS[({0, 1, 2} - set(PLANES[axis])).pop()]
    return COLORS[axis]
ATTRIBUTES = {"Move": "position", "Rotate": "rotation", "Scale": "scale"}
ProjectPoint = Callable[[np.ndarray], QPointF | None]


def handles(anchor: np.ndarray, size: float, mode: str,
            project: ProjectPoint, axes=AXES) -> dict[int, list[QPointF]]:
    result = {}
    for axis in range(3):
        first, second = AXES[(axis + 1) % 3], AXES[(axis + 2) % 3]
        if mode == "Rotate":
            points = [anchor + size * (cos(a) * first + sin(a) * second)
                      for a in np.linspace(0, 2 * pi, 65)]
        else:
            points = [anchor, anchor + axes[axis] * size]
        pixels = [project(point) for point in points]
        if all(pixel is not None for pixel in pixels):
            result[axis] = pixels
    if mode == "Scale":
        low, high = PLANE_SPAN
        for key, (a, b) in PLANES.items():
            corners = [(low, low), (high, low), (high, high), (low, high), (low, low)]
            pixels = [project(anchor + size * (x * axes[a] + y * axes[b])) for x, y in corners]
            if all(pixel is not None for pixel in pixels):
                result[key] = pixels
    centre = project(anchor)
    if mode == "Scale" and centre is not None:
        corners = [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]
        result[UNIFORM] = [centre + QPointF(x * SQUARE, y * SQUARE) for x, y in corners]
    return result


def inside(points: list[QPointF], cursor: QPointF) -> bool:
    """Point-in-polygon (even-odd) for a closed screen outline."""
    x, y = cursor.x(), cursor.y()
    hit = False
    for p, q in zip(points, points[1:]):
        if (p.y() > y) != (q.y() > y) and x < p.x() + (y - p.y()) * (q.x() - p.x()) / (q.y() - p.y()):
            hit = not hit
    return hit


def hit_test(paths: dict[int, list[QPointF]], cursor: QPointF) -> int | None:
    mouse = np.array((cursor.x(), cursor.y()))
    if UNIFORM in paths and inside(paths[UNIFORM], cursor):
        return UNIFORM
    for key in PLANES:
        if key in paths and inside(paths[key], cursor):
            return key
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


def rotate_about(item, pivot, axis, angle):
    if angle == 0:
        return item
    delta = pose_matrix((0, 0, 0), AXES[axis] * angle, (1, 1, 1))[:3, :3]
    orientation = pose_matrix((0, 0, 0), item.rotation, (1, 1, 1))[:3, :3]
    r = delta @ orientation
    # Recover Z-Y-X Euler angles. At a pole X and Z describe the same rotation.
    horizontal = np.hypot(r[0, 0], r[1, 0])
    y = atan2(-r[2, 0], horizontal)
    if horizontal > 1e-9:
        x, z = atan2(r[2, 1], r[2, 2]), atan2(r[1, 0], r[0, 0])
    else:
        x, z = 0., atan2(-r[0, 1], r[1, 1])
    position = pivot + delta @ (np.asarray(item.position) - pivot)
    return replace(item, position=tuple(position), rotation=tuple(map(degrees, (x, y, z))))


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

    source_vertex: np.ndarray | None = None
    target_vertex: np.ndarray | None = None
    custom_anchor: bool = False
    each_origin: bool = False
    axes: np.ndarray = field(default_factory=lambda: AXES)

    @property
    def attribute(self) -> str:
        return ATTRIBUTES[self.mode]

    def update(self, mouse: QPointF, project: ProjectPoint, snap: bool, move_step: float = .25,
               rotation_step: float = 15.) -> None:
        center = project(self.anchor)
        if center is None:
            return
        if self.mode == "Scale":
            self.scale(mouse, center, project, snap)
            return
        endpoint = project(self.anchor + self.axes[self.axis] * self.size)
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
            step = rotation_step
        else:
            if length < 3:
                return
            amount = np.dot((delta.x(), delta.y()), direction) / length ** 2 * self.size
            step = move_step
        if snap:
            amount = round(amount / step) * step
        self.preview = {}
        for item in self.originals:
            if self.mode == "Move":
                position = np.asarray(item.position) + self.axes[self.axis] * amount
                edited = replace(item, position=tuple(position))
            else:
                pivot = np.asarray(item.position) if self.each_origin else self.anchor
                edited = rotate_about(item, pivot, self.axis, amount)
            self.preview[item.id] = edited

    def snap_vertex(self, target):
        self.target_vertex = target
        self.preview.clear()
        if target is not None:
            offset = target - self.source_vertex
            for item in self.originals:
                self.preview[item.id] = replace(item, position=tuple(item.position + offset))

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
            direction3 = sum(self.axes[a] for a in SCALED[self.axis])
            endpoint = project(self.anchor + direction3 * self.size)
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
            for axis in SCALED[self.axis]:
                values[axis] = max(.001, values[axis] * factor)
            position = item.position
            if self.custom_anchor:
                # NodeEdit stores scale in the mesh's own basis. Apply that same stretch
                # to its offset so a picked hinge stays fixed even on a tilted piece.
                rotation = pose_matrix((0, 0, 0), item.rotation, (1, 1, 1))[:3, :3]
                offset = rotation.T @ (np.asarray(position) - self.anchor)
                ratios = np.divide(values, item.scale, out=np.ones(3), where=np.asarray(item.scale) != 0)
                position = tuple(self.anchor + rotation @ (offset * ratios))
            elif not self.each_origin:
                offset = self.axes @ (np.asarray(position) - self.anchor)
                offset[list(SCALED[self.axis])] *= factor
                position = tuple(self.anchor + self.axes.T @ offset)
            self.preview[item.id] = replace(item, position=position, scale=tuple(values))
