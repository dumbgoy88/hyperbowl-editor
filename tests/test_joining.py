from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt

from hbeditor.commands.document import Document
from hbeditor.model.backend import Project
from hbeditor.model.demo import template
from hbeditor.model.meshes import Instance
from hbeditor.viewport.camera import Camera, transform
from hbeditor.viewport.gizmo import Drag
from hbeditor.viewport.raycast import VertexPicker
from hbeditor.viewport.widget import GLViewport
from hbeditor.views.window import MainWindow


def test_rotation_step_persists(qtbot, monkeypatch, tmp_path):
    settings = QSettings(str(tmp_path / "editor.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr("hbeditor.views.window.QSettings", lambda: settings)
    first = MainWindow()
    qtbot.addWidget(first)
    assert first.viewport.gl.rotation_step == 15
    first.angle.setCurrentIndex(first.angle.findData(45))
    second = MainWindow()
    qtbot.addWidget(second)
    assert second.viewport.gl.rotation_step == second.angle.currentData() == 45


def test_local_axes_use_last_selection_and_drive_move_and_scale(qtbot):

    window = MainWindow()
    qtbot.addWidget(window)
    view = window.viewport.gl
    first, last = Instance("a", "box"), Instance("b", "box", rotation=(0, 0, 90))
    view.document.select({"a"})
    view.document.select({"a", "b"})
    view.local_axes = True
    axes = view.axes((last, first), "Move")
    np.testing.assert_allclose(axes[0], [0, 1, 0], atol=1e-9)
    for mode in ("Move", "Scale"):
        drag = Drag(mode, 0, QPointF(), np.zeros(3), 1, (last,), {}, axes=axes)
        drag.update(QPointF(0, 100), lambda p: QPointF(*(p[:2] * 100)), False)
        item = drag.preview[last.id]
        if mode == "Move":
            np.testing.assert_allclose(item.position, [0, 1, 0], atol=1e-9)
        else:
            assert item.scale == (2, 1, 1)


def test_each_origin_and_shared_rotation_with_existing_tilt():

    items = (Instance("a", "box", (1, 0, 0), (10, 20, 30)), Instance("b", "box", (-1, 0, 0)))
    turn = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
    for each in (False, True):
        drag = Drag("Rotate", 2, QPointF(10, 0), np.zeros(3), 1, items, {}, each_origin=each)
        drag.update(QPointF(0, 10), lambda p: QPointF(*(p[:2] * 10)), False)
        for original in items:
            result = drag.preview[original.id]
            expected = original.position if each else turn @ original.position
            np.testing.assert_allclose(result.position, expected, atol=1e-9)
            np.testing.assert_allclose(transform(result)[:3, :3], turn @ transform(original)[:3, :3], atol=1e-9)


def test_vertex_picker_prefers_front_of_transformed_thin_box():

    # Aim at the rear corner, a little closer to the cursor than the exposed front corner.
    camera = Camera(yaw=0, pitch=0, distance=5, target=np.zeros(3))
    matrix = camera.matrix(1)
    corners = np.array([[x, y, z] for z in (-.05, .05) for y in (-1, 1) for x in (-1, 1)])
    mesh = SimpleNamespace(positions=corners, indices=np.array([0, 1, 3, 0, 3, 2, 4, 5, 7, 4, 7, 6]))
    doc = SimpleNamespace(provider=SimpleNamespace(meshes=lambda model: [mesh]))
    item = Instance("a", "box", (.1, .2, 0), (0, 0, 15), (.8, .7, 1))
    pose = transform(item)
    world = corners @ pose[:3, :3].T + pose[:3, 3]
    clip = matrix @ np.append(world[3], 1)
    pixel = (clip[:2] / clip[3] * [1, -1] + 1) * 250
    picker = VertexPicker(doc, [item], matrix, 500, 500, camera.eye)
    np.testing.assert_allclose(picker.nearest(QPointF(*pixel)), world[7])
    assert picker.nearest(QPointF(5, 5)) is None


def test_vertex_drag_commits_selection_together(qtbot, monkeypatch):

    document = Document(Project(template(), "demo"))
    view = GLViewport(document)
    qtbot.addWidget(view)
    items = view.items[:2]
    document.select({item.id for item in items})
    points = {"source": np.array([3., 2., 1.]), "target": np.array([5., 4., 3.])}
    monkeypatch.setattr(view, "vertex_at", lambda point, group, *args: points[group])
    qtbot.keyPress(view, Qt.Key.Key_V)
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=QPoint(15, 15))
    qtbot.keyRelease(view, Qt.Key.Key_V)
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=QPoint(150, 90))
    for old, new in zip(items, view.items):
        np.testing.assert_allclose(new.position, np.asarray(old.position) + 2)
    assert document.undo.count() == 1
    document.undo.undo()
    assert view.items[:2] == items


def test_pivot_placement_with_v_and_escape(qtbot, monkeypatch):

    window = MainWindow()
    qtbot.addWidget(window)
    view = window.viewport.gl
    point = np.array([1., 2., 3.])
    monkeypatch.setattr(view, "vertex_at", lambda pos, group: point if group == "all" else None)
    qtbot.keyClick(view, Qt.Key.Key_P)
    assert view.placing_pivot and window.pivot.currentText() == "Custom point"
    qtbot.keyPress(view, Qt.Key.Key_V)
    qtbot.mouseClick(view, Qt.MouseButton.LeftButton)
    qtbot.keyRelease(view, Qt.Key.Key_V)
    np.testing.assert_equal(view.custom_pivot, point)
    assert not view.placing_pivot
    qtbot.keyClick(view, Qt.Key.Key_P)
    qtbot.keyClick(view, Qt.Key.Key_Escape)
    assert view.custom_pivot is None and not view.placing_pivot


def test_custom_scale_anchors_point_on_rotated_mesh():
    item = Instance("ramp", "ramp", (4., 2., 0.), (0., 0., 35.))
    corner = np.array([2., 1., 0., 1.])
    anchor = (transform(item) @ corner)[:3]
    drag = Drag("Scale", 0, QPointF(), anchor, 1., (item,), {}, custom_anchor=True)
    drag.update(QPointF(100, 0), lambda p: QPointF(*(p[:2] * 100)), False)
    np.testing.assert_allclose(drag.preview[item.id].scale, (2., 1., 1.))
    np.testing.assert_allclose((transform(drag.preview[item.id]) @ corner)[:3], anchor)


def test_rotation_uses_chosen_increment():
    item = Instance("ramp", "ramp")
    drag = Drag("Rotate", 2, QPointF(100, 0), np.zeros(3), 1., (item,), {})
    drag.update(QPointF(100, 80), lambda p: QPointF(*(p[:2] * 100)), True, rotation_step=30)
    np.testing.assert_allclose(drag.preview[item.id].rotation, [0, 0, 30])
