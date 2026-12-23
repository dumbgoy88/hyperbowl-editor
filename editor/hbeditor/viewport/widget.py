"""Qt viewport wiring for the camera, renderer and editing controls."""
from functools import lru_cache
from math import atan2, degrees, radians, tan
from time import monotonic

import numpy as np
from OpenGL import GL as gl
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QImage, QPainter, QPen, QPolygonF, QSurfaceFormat
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QApplication, QLabel, QStackedLayout, QWidget

from ..commands.document import Document
from ..model.native_nodes import NodeEdit, pose_matrix
from ..model.meshes import Instance, instances
from .camera import FOV, Camera, transform, unit
from .gizmo import AXES, COLORS, PLANES, SCALED, UNIFORM, Drag, handle_color, handles, hit_test
from .measure import ball_diameter, readout
from .renderer import Renderer

ASSET_MIME = "application/x-hbeditor-model"
PREFAB_MIME = "application/x-hbeditor-prefab"
BUTTON = Qt.MouseButton
MOD = Qt.KeyboardModifier
KEY = Qt.Key
FLY_KEYS = {KEY.Key_W, KEY.Key_A, KEY.Key_S, KEY.Key_D, KEY.Key_Q, KEY.Key_E, KEY.Key_Shift, KEY.Key_Control}
TOOL_KEYS = {KEY.Key_W: "Move", KEY.Key_E: "Rotate", KEY.Key_R: "Scale", KEY.Key_M: "Measure"}
BACKDROP = 1000.
FLY_SPEED = 8.             # default fly speed, world units per second (1 unit is about 10 inches)
FLY_SPEED_RANGE = (.5, 200.)


def surface_format() -> QSurfaceFormat:
    spec = QSurfaceFormat()
    spec.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    spec.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    spec.setVersion(3, 3)
    spec.setDepthBufferSize(24)
    return spec


@lru_cache(maxsize=32)
def overlay_text(text: str, color: str, ratio: float) -> QImage:
    # Rasterize small labels before compositing them into the Qt GL framebuffer.
    font = QFont("DejaVu Sans", 9)
    metrics = QFontMetrics(font)
    image = QImage(round((metrics.horizontalAdvance(text) + 2) * ratio),
                   round((metrics.height() + 2) * ratio), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.drawText(1, metrics.ascent() + 1, text)
    painter.end()
    return image


class GLViewport(QOpenGLWidget):
    unavailable = Signal(str)
    prefab_dropped = Signal(int, str, str, object)  # scene, node path, label, (x, y, z)
    pivot_requested = Signal(str)  # the pivot mode the toolbar should show
    tool_requested = Signal(str)
    fly_speed_changed = Signal(float)

    def __init__(self, document: Document) -> None:
        super().__init__()
        self.setFormat(surface_format())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(320, 235)
        self.document = document
        self.camera = Camera()
        self.mode = "Textured"
        self.tool = "Move"
        self.measure_points = []
        self.measure_ball = None
        self.snap = False
        self.rotation_step = 15
        self.local_axes = False
        self.pivot_mode = "Selection centre"
        self.custom_pivot = None
        self.placing_pivot = False
        self.back_faces = False
        self.hovered = None            # gizmo handle under the mouse
        self.grid_size = 1.            # grid cell and move-snap step, in world units
        self.grid_extent: float | None = None  # None = fit the open stage
        self.renderer: Renderer | None = None
        self.hidden_ids: set[str] = set()
        self.items: tuple[Instance, ...] = ()
        self.drag: Drag | None = None
        self.previous = QPointF()
        self.navigation = ""
        self.vertex_cache = {}
        self.keys: set[int] = set()
        self.fly_timer = QTimer(self, interval=16)
        self.fly_timer.timeout.connect(self.fly_step)
        self.fly_speed = FLY_SPEED
        self.fly_clock = 0.
        document.reset.connect(self.reset_view)
        document.textures_changed.connect(self.reload_buffers)
        document.changed.connect(self.refresh)
        document.selection_changed.connect(self.update)
        self.refresh()

    def reload_buffers(self) -> None:
        self._bounds_cache = None  # added pieces reuse paths, so their old boxes are stale
        if self.renderer:
            self.makeCurrent()
            self.renderer.reset()
            self.doneCurrent()
        self.update()

    def reset_view(self) -> None:
        if self.renderer:
            self.makeCurrent()
            self.renderer.reset()
            self.doneCurrent()
        self.camera = Camera()
        self.measure_points.clear()
        self.measure_ball = None
        self.set_pivot_mode("Selection centre")
        self.pivot_requested.emit("Selection centre")
        self.hidden_ids.clear()
        self.drag = None

    def refresh(self) -> None:
        self.vertex_cache.clear()
        self.items = self.document.instances()
        self.hidden_ids.intersection_update(item.id for item in self.items)
        self.drag = None
        self.fit_world()
        self.update()

    def set_view(self, view: str) -> None:
        self.camera.set_view(view)
        self.update()

    def visible_items(self) -> tuple[Instance, ...]:
        items = self.items
        if not getattr(self, "show_markers", False):
            # Empty points/lights have nothing to see in the game; hidden so they can't be grabbed by accident
            # (View > Show Empty Points). A selected one (e.g. from the Outliner) stays visible.
            kind = self.document.node_kind
            items = tuple(i for i in items if i.id in self.document.selection or not kind(i.id))
        if not self.hidden_ids:
            return items
        return tuple(item for item in items if item.id not in self.hidden_ids)

    def hide_selected(self) -> None:
        self.hidden_ids.update(item.id for item in self.items if item.id in self.document.selection)
        self.drag = None
        self.update()

    def isolate_selected(self) -> None:
        selected = self.document.selection.intersection(item.id for item in self.items)
        if selected:
            self.hidden_ids = {item.id for item in self.items if item.id not in selected}
            self.drag = None
            self.update()

    def unhide_all(self) -> None:
        self.hidden_ids.clear()
        self.update()

    def set_grid(self, size: float | None = None, extent: float | None | bool = False) -> None:
        """Grid cell size (also the move-snap step) and half-width (None = fit the stage)."""
        if size is not None and size > 0:
            self.grid_size = float(size)
        if extent is not False:
            self.grid_extent = float(extent) if extent else None
        self.fit_world()
        self.update()

    def fit_world(self) -> None:
        """Grid and camera range cover the open stage (shipped stages span up to ~3850 units with sky)."""
        lo, hi = self.world_bounds()
        radius = float(np.max(np.abs(np.concatenate([lo, hi])))) if lo is not None else 0.
        self.world_radius = radius
        extent = max(50., 10 ** np.ceil(np.log10(max(radius, 1.) * 1.25)) / 2, radius * 1.25)
        if self.grid_extent:
            extent = float(self.grid_extent)
        self.camera.far = max(10000., extent * 6)
        if self.renderer:
            self.renderer.grid_extent = extent
            self.renderer.grid_spacing = self.grid_size
            self.renderer.grid_height = -.18 if self.document.project.backend == "demo" else 0.

    def world_bounds(self):
        cache = getattr(self, "_bounds_cache", None)
        if cache is None or cache[0] is not self.document.provider:
            cache = self._bounds_cache = (self.document.provider, {})
        boxes = cache[1]
        los, his = [], []
        for item in self.items:
            if item.model not in boxes:
                points = [m.positions for m in self.document.provider.meshes(item.model) if len(m.positions)]
                boxes[item.model] = None if not points else (
                    np.min([p.min(0) for p in points], 0), np.max([p.max(0) for p in points], 0))
            box = boxes[item.model]
            if box is None:
                continue
            lo, hi = box
            corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            matrix = transform(item)
            world = corners @ matrix[:3, :3].T + matrix[:3, 3]
            los.append(world.min(0))
            his.append(world.max(0))
        return (np.min(los, 0), np.max(his, 0)) if los else (None, None)

    def initializeGL(self) -> None:
        try:
            if self.context().isOpenGLES() or self.context().format().version() < (3, 3):
                raise RuntimeError("OpenGL 3.3 core is required for the 3D view.")
            self.renderer = Renderer()
            self.renderer.cull = not self.back_faces
            self.fit_world()
            self.context().aboutToBeDestroyed.connect(self.release_gl)
        except Exception as error:
            QTimer.singleShot(0, lambda message=str(error): self.unavailable.emit(message))

    def release_gl(self) -> None:
        if self.renderer:
            self.makeCurrent()
            self.renderer.close()
            self.renderer = None
            self.doneCurrent()

    def view_matrix(self) -> np.ndarray:
        return self.camera.matrix(max(1, self.width()) / max(1, self.height()))

    def paintGL(self) -> None:
        if self.renderer is None:
            return
        ratio = self.devicePixelRatioF()
        gl.glViewport(0, 0, round(self.width() * ratio), round(self.height() * ratio))
        items = self.visible_items()
        if self.drag:
            items = tuple(self.drag.preview.get(item.id, item) for item in items)
        matrix = self.view_matrix()
        self.renderer.eye = self.camera.eye
        self.renderer.draw(matrix, items, self.document.provider, self.document.selection, self.mode)
        self.paint_overlay(matrix)

    def project(self, point: np.ndarray, matrix: np.ndarray) -> QPointF | None:
        clip = matrix @ np.append(point, 1.)
        if clip[3] <= .01:
            return None
        x, y = clip[:2] / clip[3]
        return QPointF((x + 1) * self.width() / 2, (1 - y) * self.height() / 2)

    def set_pivot_mode(self, mode):
        self.pivot_mode = mode
        self.custom_pivot = None
        self.placing_pivot = mode == "Custom point"  # the next click places it
        self.cancel_drag()

    def axes(self, selected, mode):
        if self.local_axes and mode in ("Move", "Scale"):
            items = {item.id: item for item in selected}
            active = next(items[key] for key in reversed(self.document.selection_order) if key in items)
            return pose_matrix((0, 0, 0), active.rotation, (1, 1, 1))[:3, :3].T
        return AXES

    def gizmo(self, mode=None) -> tuple[tuple[Instance, ...], np.ndarray, float]:
        selected = tuple(item for item in self.visible_items()
                         if item.id in self.document.selection and item.transformable)
        if self.tool == "Measure" or not selected:
            return (), np.zeros(3), 0.
        positions = [self.drag.preview.get(item.id, item).position if self.drag else item.position
                     for item in selected]
        use_custom = self.custom_pivot is not None and (mode or self.tool) in ("Rotate", "Scale")
        center = self.custom_pivot if use_custom else np.mean(positions, axis=0)
        distance = np.linalg.norm(center - self.camera.eye)
        size = 2 * max(.10, distance) * tan(radians(FOV / 2)) * 64 / max(1, self.height())
        return selected, center, size

    def vertex_at(self, point, group, radius=12.):
        from .raycast import VertexPicker
        items = tuple(i for i in self.visible_items()
                      if group == "all"
                      or group == "source" and i.transformable and i.id in self.document.selection
                      or group == "target" and i.id not in self.document.selection)
        matrix = self.view_matrix()
        key = (matrix.tobytes(), self.width(), self.height(), tuple(i.id for i in items))
        cached = self.vertex_cache.get(group)
        if cached is None or cached[0] != key:
            picker = VertexPicker(self.document, items, matrix, self.width(), self.height(), self.camera.eye)
            self.vertex_cache[group] = (key, picker)
        return self.vertex_cache[group][1].nearest(point, radius)

    def paint_overlay(self, matrix: np.ndarray) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ratio = self.devicePixelRatioF()
        markers = []
        if self.drag and self.drag.source_vertex is not None:
            target = self.drag.target_vertex
            markers.append((self.drag.source_vertex if target is None else target, "#61efff", 7))
            if target is not None:
                markers.append((target, "#ffbc46", 4))
        elif KEY.Key_V in self.keys and (self.placing_pivot or self.tool == "Move"):
            vertex = self.vertex_at(self.previous, "all" if self.placing_pivot else "source")
            if vertex is not None:
                markers.append((vertex, "#61efff", 7))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for vertex, color, radius in markers:
            pixel = self.project(vertex, matrix)
            if pixel is not None:
                painter.setPen(QPen(QColor(color), 2))
                painter.drawEllipse(pixel, radius, radius)
        if self.custom_pivot is not None:
            point = self.project(self.custom_pivot, matrix)
            if point is not None:
                painter.setPen(QPen(QColor("#ffd45a"), 2))
                painter.drawEllipse(point, 7, 7)
        if self.placing_pivot:
            painter.drawImage(QPointF(14, 58), overlay_text("Click to place pivot · Esc clears", "#ffd45a", ratio))
        if self.hidden_ids:
            label = overlay_text(f"{len(self.hidden_ids)} hidden", "#b8c9d8", ratio)
            painter.drawImage(QPointF(14, self.height() - 32), label)
        if not self.document.provider.names():
            reason = getattr(self.document.provider, "reason", "No models in pack")
            painter.drawImage(QPointF(14, 12), overlay_text(reason, "#b8c9d8", ratio))
        selected, center, size = self.gizmo(self.drag.mode if self.drag else self.tool)
        if selected:
            mode = "Scale" if self.drag and self.drag.mode == "Scale" else self.tool
            paths = handles(center, size, mode, lambda p: self.project(p, matrix), self.axes(selected, mode))
            active = SCALED.get(self.drag.axis, ()) if self.drag and self.drag.mode == "Scale" else ()
            for axis, points in paths.items():
                color = QColor(handle_color(axis))
                lit = (self.hovered == axis if self.drag is None
                       else self.drag.axis == axis or axis < 3 and axis in active)
                painter.setPen(QPen(color.lighter(135) if lit else color, 3.5 if lit else 2.5))
                if axis == UNIFORM or axis in PLANES:
                    fill = QColor(color)
                    fill.setAlpha(170 if lit else 70)
                    painter.setBrush(fill)
                    painter.drawPolygon(QPolygonF(points))
                    continue
                painter.drawPolyline(QPolygonF(points))
                if mode == "Scale":
                    p = points[-1]
                    painter.fillRect(QRectF(p.x()-4, p.y()-4, 8, 8), color)
                elif self.tool == "Move":
                    tip, base = points[-1], points[0]
                    direction = unit(np.array((tip.x()-base.x(), tip.y()-base.y())))
                    normal = np.array((-direction[1], direction[0]))
                    sides = [-10 * direction + side * 4 * normal for side in (-1, 1)]
                    painter.setBrush(color)
                    painter.drawPolygon(QPolygonF([tip, *(tip + QPointF(*side) for side in sides)]))
        if self.tool == "Measure":
            self.paint_measure(painter, matrix, ratio)
        if self.drag and self.drag.mode == "Scale":
            axis = "all axes" if self.drag.axis == UNIFORM else " + ".join("XYZ"[a] for a in SCALED[self.drag.axis])
            hint = (f"Scale ×{self.drag.factor:.2f} ({axis})" + ("   X/Y/Z: one axis · Shift+X/Y/Z: the other two · click or Enter applies · "
                                                                  "Esc or right-click cancels · Shift snaps 0.1"
                                                                  if self.drag.modal else ""))
            painter.drawImage(QPointF(14, 34), overlay_text(hint, "#e6edf3", ratio))
        elif self.navigation == "Fly":
            hint = (f"Fly speed {self.fly_speed:.3g}   Wheel: faster/slower · Shift: ×3 · Ctrl: ×¼ · "
                    "WASD move, Q/E down/up")
            painter.drawImage(QPointF(14, 34), overlay_text(hint, "#e6edf3", ratio))
        right, up, _ = self.camera.basis
        origin = QPointF(self.width() - 45, self.height() - 39)
        for axis, label in enumerate("XYZ"):
            color = QColor(COLORS[axis])
            painter.setPen(QPen(color, 2))
            end = origin + QPointF(right[axis] * 22, -up[axis] * 22)
            painter.drawLine(origin, end)
            painter.drawImage(end + QPointF(3, -8), overlay_text(label, COLORS[axis], ratio))
        painter.end()

    def paint_measure(self, painter, matrix, ratio):
        points = [self.project(point, matrix) for point in self.measure_points]
        painter.setPen(QPen(QColor("#5df1e6"), 2))
        for point in points:
            if point is not None:
                painter.drawEllipse(point, 4, 4)
        lines = ("Click the first surface" if not points else "Click the second surface",)
        if len(points) == 2:
            if all(p is not None for p in points):
                painter.drawLine(*points)
            if self.measure_ball is None:
                pack = getattr(self.document.provider, "pack", None)
                self.measure_ball = ball_diameter(getattr(pack, "common", None))
            lines = readout(*self.measure_points, self.measure_ball)
        for i, line in enumerate(lines):
            pos = QPointF(14, 58 + 20 * i)
            label = overlay_text(line, "#ffffff", ratio)
            painter.fillRect(QRectF(pos, label.deviceIndependentSize()), QColor(20, 27, 34, 210))
            painter.drawImage(pos, label)

    def pick(self, position: QPointF) -> str | None:
        if not self.renderer:
            return None
        self.makeCurrent()
        try:
            ratio = self.devicePixelRatioF()
            return self.renderer.pick(int(position.x() * ratio), int(position.y() * ratio),
                                      round(self.width() * ratio), round(self.height() * ratio),
                                      self.defaultFramebufferObject(), self.view_matrix(),
                                      self.visible_items(), self.document.provider)
        finally:
            self.doneCurrent()

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        self.previous = event.position()
        if self.drag and event.button() == BUTTON.RightButton and not self.drag.modal:
            self.cancel_drag()  # right-click during a drag puts the piece back
            return
        if self.drag and self.drag.modal:
            if event.button() == BUTTON.LeftButton:
                self.commit_drag()
            else:
                self.cancel_drag()
            return
        if event.button() == BUTTON.RightButton:
            self.navigation = "Fly"
            self.fly_clock = 0.
            self.fly_timer.start()
            self.update()  # shows the fly speed hint
        elif event.button() == BUTTON.MiddleButton:
            self.navigation = "Pan"
        elif event.button() == BUTTON.LeftButton and event.modifiers() & MOD.AltModifier:
            self.navigation = "Orbit"
        elif event.button() == BUTTON.LeftButton:
            if self.placing_pivot:
                from .raycast import cast
                if KEY.Key_V in self.keys:
                    point = self.vertex_at(event.position(), "all")
                else:
                    hit = cast(self.document, self.visible_items(), *self.ray(event.position()))
                    point = hit[0] if hit is not None else None
                if point is not None:
                    self.custom_pivot = point
                    self.placing_pivot = False
                    self.update()
                return
            if self.tool == "Measure":
                from .raycast import cast
                hit = cast(self.document, self.visible_items(), *self.ray(event.position()))
                if hit is not None:
                    if len(self.measure_points) == 2:
                        self.measure_points.clear()
                    self.measure_points.append(hit[0])
                    self.update()
                return
            selected, center, size = self.gizmo()
            if selected:
                if self.tool == "Move" and KEY.Key_V in self.keys:
                    source = self.vertex_at(event.position(), "source", np.inf)
                    if source is not None:
                        self.drag = Drag("Move", -1, event.position(), center, size, selected, {}, source_vertex=source)
                        self.update()
                    return
                matrix = self.view_matrix()
                axes = self.axes(selected, self.tool)
                paths = handles(center, size, self.tool, lambda p: self.project(p, matrix), axes)
                axis = hit_test(paths, event.position())
                if axis is not None:
                    self.drag = Drag(self.tool, axis, event.position(), center, size, selected, {},
                                     custom_anchor=self.custom_pivot is not None,
                                     each_origin=self.pivot_mode == "Each origin", axes=axes)
                    return
            pick = self.pick(event.position())
            current = {pick} if pick else set()
            if event.modifiers() & (MOD.ControlModifier | MOD.ShiftModifier):
                current = self.document.selection ^ current
            self.document.select(current)
        if self.navigation:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def handle_at(self, point: QPointF) -> int | None:
        """The gizmo handle a click at `point` would grab."""
        selected, center, size = self.gizmo()
        if not selected:
            return None
        matrix = self.view_matrix()
        return hit_test(handles(center, size, self.tool, lambda p: self.project(p, matrix),
                                self.axes(selected, self.tool)), point)

    def refresh_drag(self, point: QPointF | None = None, snap: bool | None = None) -> None:
        if not self.drag:
            return
        point = point if point is not None else QPointF(self.mapFromGlobal(QCursor.pos()))
        if snap is None:
            snap = self.snap or bool(QApplication.keyboardModifiers() & MOD.ShiftModifier)
        if self.drag.source_vertex is not None:
            self.drag.snap_vertex(self.vertex_at(point, "target"))
            self.update()
            return
        matrix = self.view_matrix()
        self.drag.update(point, lambda p: self.project(p, matrix), snap, self.grid_size, self.rotation_step)
        self.update()

    def mouseMoveEvent(self, event) -> None:
        point = event.position()
        delta = point - self.previous
        self.previous = point
        if self.drag:
            self.refresh_drag(point, self.snap or bool(event.modifiers() & MOD.ShiftModifier))
        elif self.navigation == "Pan":
            self.camera.pan(delta.x(), delta.y(), self.height())
        elif self.navigation:
            self.camera.turn(delta.x(), delta.y(), self.navigation == "Fly")
        elif KEY.Key_V not in self.keys:
            if (handle := self.handle_at(point)) != self.hovered:
                self.hovered = handle
                self.update()
            return
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.drag and not self.drag.modal and event.button() == BUTTON.LeftButton:
            if self.drag.source_vertex is not None:
                self.refresh_drag(event.position())
            self.commit_drag()
        end = {"Orbit": BUTTON.LeftButton, "Pan": BUTTON.MiddleButton, "Fly": BUTTON.RightButton}
        if end.get(self.navigation) == event.button():
            self.stop_navigation()

    def cancel_drag(self) -> None:
        self.drag = None
        self.update()

    def start_modal_scale(self) -> bool:
        """Keyboard S: scale the selection by moving the mouse toward or away from it."""
        selected, center, size = self.gizmo("Scale")
        if not selected:
            return False
        cursor = QPointF(self.mapFromGlobal(QCursor.pos()))
        self.drag = Drag("Scale", UNIFORM, cursor, center, size, selected, {}, modal=True,
                         custom_anchor=self.custom_pivot is not None,
                         each_origin=self.pivot_mode == "Each origin", axes=self.axes(selected, "Scale"))
        self.update()
        return True

    def commit_drag(self) -> None:
        if self.drag:
            drag, self.drag = self.drag, None
            nodes = self.document.node_items()
            node_edits = {
                nodes[key].path: NodeEdit(nodes[key].path, item.position, item.rotation, item.scale)
                for key, item in drag.preview.items() if key in nodes
            }
            edits = {}
            for record in self.document.stage.records:
                item = drag.preview.get(record.id)
                if item is None:
                    continue
                edited = record
                for field, offset, _ in record.parameters():
                    name = field.name.lower()
                    if name in (drag.attribute, "position"):
                        edited = edited.with_value(field, offset, getattr(item, name))
                if edited != record:
                    edits[record.id] = edited
            label = f"{drag.mode} selection"
            if node_edits and edits:
                self.document.undo.beginMacro(label)
            try:
                if node_edits:
                    self.document.set_node_edits(node_edits, label)
                if edits:
                    self.document.change(self.document.stage.update(edits), label)
            finally:
                if node_edits and edits:
                    self.document.undo.endMacro()
            self.update()

    def stop_navigation(self) -> None:
        self.navigation = ""
        self.fly_timer.stop()
        self.keys.clear()
        self.unsetCursor()
        self.update()

    def focusOutEvent(self, event) -> None:
        self.stop_navigation()
        self.drag = None
        self.update()
        super().focusOutEvent(event)

    def set_fly_speed(self, speed: float) -> None:
        speed = float(np.clip(speed, *FLY_SPEED_RANGE))
        if speed != self.fly_speed:
            self.fly_speed = speed
            self.fly_speed_changed.emit(speed)
            self.update()

    def wheelEvent(self, event) -> None:
        if self.navigation == "Fly":  # Unreal/Unity style: the wheel sets the fly speed while flying
            self.set_fly_speed(self.fly_speed * 1.25 ** (event.angleDelta().y() / 120))
            return
        self.camera.distance = float(np.clip(self.camera.distance * (.88 ** (event.angleDelta().y() / 120)),
                                             .06, max(5000., getattr(self, "world_radius", 0.) * 3)))
        self.update()

    def keyPressEvent(self, event) -> None:
        if self.navigation == "Fly" and event.key() in FLY_KEYS:
            self.keys.add(event.key())
        elif event.key() == KEY.Key_V and not event.modifiers() and not self.navigation:
            self.keys.add(KEY.Key_V)
            self.update()
        elif event.key() in TOOL_KEYS and not event.modifiers() and not self.navigation and not self.drag:
            self.tool_requested.emit(TOOL_KEYS[event.key()])
        elif event.key() == KEY.Key_P and not event.modifiers() and not self.navigation and not self.drag:
            self.pivot_requested.emit("Custom point")
            self.pivot_mode = "Custom point"
            self.placing_pivot = True
            self.update()
        elif event.key() == KEY.Key_Escape and self.placing_pivot:
            self.set_pivot_mode("Selection centre")
            self.pivot_requested.emit("Selection centre")
        elif event.key() == KEY.Key_Escape and self.tool == "Measure":
            self.measure_points.clear()
            self.update()
        elif event.key() == KEY.Key_Escape and self.drag:
            self.cancel_drag()
        elif self.drag and self.drag.modal and event.key() in (KEY.Key_Return, KEY.Key_Enter):
            self.commit_drag()
        elif self.drag and self.drag.modal and event.key() in (KEY.Key_X, KEY.Key_Y, KEY.Key_Z):
            axis = (KEY.Key_X, KEY.Key_Y, KEY.Key_Z).index(event.key())
            if event.modifiers() & MOD.ShiftModifier:  # Blender style: Shift+Z scales X and Y
                axis = next(key for key, pair in PLANES.items() if axis not in pair)
            self.drag.axis = UNIFORM if self.drag.axis == axis else axis
            self.refresh_drag()
        elif (event.key() == KEY.Key_S and not self.navigation and not self.drag
              and event.modifiers() in (MOD.NoModifier, MOD.KeypadModifier) and self.start_modal_scale()):
            pass
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if not event.isAutoRepeat():
            self.keys.discard(event.key())
            if event.key() == KEY.Key_V:
                self.update()
        super().keyReleaseEvent(event)

    def fly_step(self) -> None:
        now = monotonic()
        seconds = min(now - self.fly_clock, .1) if self.fly_clock else self.fly_timer.interval() / 1000
        self.fly_clock = now
        if not self.keys:
            return
        right, _, back = self.camera.basis
        pressed = self.keys.__contains__
        direction = (int(pressed(KEY.Key_D)) - int(pressed(KEY.Key_A))) * right
        direction += (int(pressed(KEY.Key_S)) - int(pressed(KEY.Key_W))) * back
        direction += np.array([0, int(pressed(KEY.Key_E)) - int(pressed(KEY.Key_Q)), 0])
        boost = 3. if pressed(KEY.Key_Shift) else .25 if pressed(KEY.Key_Control) else 1.
        self.camera.target += unit(direction) * self.fly_speed * seconds * boost
        self.update()

    def backdrops(self) -> set[str]:
        """The lane's own sky, sea and far mountains: over 1,000 units wide, when no lane's playable part passes 700."""
        from .raycast import instance_bounds
        nodes, added = self.document.node_items(), self.document.copy_paths()
        return {item.id for item in self.items if item.id in nodes and nodes[item.id].path not in added
                and (box := instance_bounds(self.document, item)) and np.linalg.norm(box[1] - box[0]) > BACKDROP}

    def view_start(self) -> None:
        """Look at the pins from behind the ball, as the player does (the whole lane when it has no ball)."""
        places = {self.document.node_label(item.id).casefold(): np.array(item.position) for item in self.items}
        ball = places.get("real_ball")
        pins = next((place for name, place in sorted(places.items()) if name.startswith("a_pin")), None)
        if ball is None or pins is None:
            self.frame(False)
            return
        back = ball - pins
        self.camera.target = ball + [0., 1., 0.]
        self.camera.yaw = degrees(atan2(back[0], back[2])) % 360
        self.camera.pitch, self.camera.distance = 22., 12.
        self.update()

    def frame(self, selected: bool = True) -> None:
        points = []
        items = self.visible_items()
        if not selected:
            backdrops = self.backdrops()
            items = [item for item in items if item.id not in backdrops] or items
        for item in items:
            if selected and item.id not in self.document.selection:
                continue
            matrix = transform(item)
            for mesh in self.document.provider.meshes(item.model):
                if not len(mesh.positions):
                    continue
                lo, hi = mesh.positions.min(0), mesh.positions.max(0)
                for x in (lo[0], hi[0]):
                    for y in (lo[1], hi[1]):
                        for z in (lo[2], hi[2]):
                            points.append((matrix @ (x, y, z, 1))[:3])
        if points:
            lo, hi = np.min(points, 0), np.max(points, 0)
            self.camera.target = (lo + hi) / 2
            aspect = min(1., self.width() / max(1, self.height()))
            radius = max(float(np.linalg.norm(hi - lo)) / 2, .15)
            self.camera.distance = radius / (tan(radians(FOV / 2)) * max(aspect, .1)) * 1.15
            self.update()

    def ground(self, point: QPointF) -> tuple[float, float, float] | None:
        inverse = np.linalg.inv(self.view_matrix())
        x, y = 2 * point.x() / max(1, self.width()) - 1, 1 - 2 * point.y() / max(1, self.height())
        far = inverse @ (x, y, 1, 1)
        eye = self.camera.eye
        direction = far[:3] / far[3] - eye
        if abs(direction[1]) < 1e-8:
            return None
        distance = -eye[1] / direction[1]
        if distance <= 0:
            return None
        target = eye + direction * distance
        if self.snap:
            target = np.round(target / self.grid_size) * self.grid_size
        return float(target[0]), 0., float(target[2])

    def ray(self, point: QPointF) -> tuple[np.ndarray, np.ndarray]:
        """World-space (origin, direction) of the camera ray through a widget pixel."""
        inverse = np.linalg.inv(self.view_matrix())
        x, y = 2 * point.x() / max(1, self.width()) - 1, 1 - 2 * point.y() / max(1, self.height())
        near, far = inverse @ (x, y, -1, 1), inverse @ (x, y, 1, 1)
        near, far = near[:3] / near[3], far[:3] / far[3]
        return near, unit(far - near)

    def surface(self, point: QPointF) -> tuple[float, float, float] | None:
        """The first level surface under a pixel, else the ground plane (y = 0)."""
        from .raycast import cast
        origin, direction = self.ray(point)
        hit = cast(self.document, self.visible_items(), origin, direction)
        if hit is None:
            return self.ground(point)
        target = hit[0]
        if self.snap:
            g = self.grid_size
            target = np.array([round(target[0] / g) * g, target[1], round(target[2] / g) * g])
        return float(target[0]), float(target[1]), float(target[2])

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if (self.document.project.backend == "demo" and mime.hasFormat(ASSET_MIME)
                or self.document.project.backend == "native" and mime.hasFormat(PREFAB_MIME)):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(ASSET_MIME) or event.mimeData().hasFormat(PREFAB_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        if event.mimeData().hasFormat(PREFAB_MIME):
            import json
            try:
                data = json.loads(bytes(event.mimeData().data(PREFAB_MIME)).decode())
                scene, path, label = int(data["scene"]), str(data["path"]), str(data.get("label", ""))
            except (ValueError, KeyError, TypeError):
                return
            position = self.surface(event.position())
            if position is not None:
                self.prefab_dropped.emit(scene, path, label, position)
                event.acceptProposedAction()
            return
        if event.mimeData().hasFormat(ASSET_MIME) and (position := self.ground(event.position())) is not None:
            model = bytes(event.mimeData().data(ASSET_MIME)).decode("utf-8", errors="replace")
            self.document.place(model, position)
            event.acceptProposedAction()


class Viewport(QWidget):
    def __init__(self, document: Document) -> None:
        super().__init__()
        self.stack = QStackedLayout(self)
        self.gl = GLViewport(document)
        self.gl.unavailable.connect(self.fallback)
        self.message = QLabel()
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.stack.addWidget(self.gl)
        self.stack.addWidget(self.message)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self.check_context)

    def check_context(self) -> None:
        if not self.gl.isValid():
            self.fallback("An OpenGL context could not be created.")

    def fallback(self, detail: str) -> None:
        self.message.setText(f"3D view unavailable\n{detail}\n\nUse the Outliner, Properties and Script panels to edit the stage.")
        self.stack.setCurrentWidget(self.message)
