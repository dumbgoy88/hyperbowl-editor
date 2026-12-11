from unittest.mock import Mock

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QShortcut

from hbeditor.commands.document import Document
from hbeditor.model.backend import Project
from hbeditor.model.demo import template
from hbeditor.viewport.camera import Camera
from hbeditor.viewport.widget import GLViewport
from hbeditor.views.outliner import Outliner
from hbeditor.views.window import MainWindow


def test_view_presets():
    camera = Camera()
    target, distance = camera.target.copy(), camera.distance
    for preset, angles in (("front", (0., 0.)), ("side", (90., 0.)), ("top", (0., 89.9))):
        camera.set_view(preset)
        assert (camera.yaw, camera.pitch) == angles
        camera.set_view("opposite")
        assert (camera.yaw, camera.pitch) == (angles[0] + 180., angles[1])
        np.testing.assert_array_equal(camera.target, target)
        assert camera.distance == distance


@pytest.fixture
def document(qapp):
    return Document(Project(template(), "demo"))


def test_visibility_and_picking(qtbot, monkeypatch, document):
    view = GLViewport(document)
    qtbot.addWidget(view)
    first, second = view.items[:2]
    document.select({first.id, second.id})
    view.hide_selected()
    assert view.hidden_ids == {first.id, second.id}
    assert not view.gizmo()[0]
    view.refresh()
    document.select({first.id})
    view.isolate_selected()
    assert [item.id for item in view.visible_items()] == [first.id]

    renderer = Mock()
    with monkeypatch.context() as patch:
        patch.setattr(view, "renderer", renderer)
        for method in ("makeCurrent", "doneCurrent", "defaultFramebufferObject", "paint_overlay"):
            patch.setattr(view, method, Mock())
        patch.setattr("hbeditor.viewport.widget.gl.glViewport", Mock())
        view.paintGL()
        view.pick(QPointF(5, 5))
        assert renderer.draw.call_args.args[1] == (first,)
        assert renderer.pick.call_args.args[-2] == (first,)

    view.unhide_all()
    assert view.visible_items() == view.items
    view.hide_selected()
    assert document.undo.count() == 0
    document.open(document.project)
    assert not view.hidden_ids


def test_outliner_filter(qapp, qtbot, document):
    panel = Outliner(document)
    qtbot.addWidget(panel)
    ball = next(record for record in document.stage.records if record.label == "Bowling_Ball")
    group = panel.items[ball.id].parent()
    group.setExpanded(False)
    panel.filter.setText("LiNg_b")
    assert not panel.items[ball.id].isHidden()
    assert group.isExpanded() and not group.isHidden()
    assert group.parent().isExpanded() and not group.parent().isHidden()
    assert all(item.isHidden() for key, item in panel.items.items() if key != ball.id)
    panel.refresh()
    group = panel.items[ball.id].parent()
    assert group.isExpanded()
    panel.filter.clear()
    assert not group.isExpanded()
    assert all(not item.isHidden() for item in panel.items.values())
    panel.show()
    qapp.setActiveWindow(panel)
    panel.tree.setFocus()
    qtbot.waitUntil(panel.tree.hasFocus)
    qtbot.keyClick(panel.tree, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert panel.filter.hasFocus()


def test_shortcuts_belong_to_viewport(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    window = MainWindow()
    qtbot.addWidget(window)
    view = window.viewport.gl
    shortcuts = {s.key().toString(): s for s in view.findChildren(QShortcut)}
    for digit, preset in ((7, "top"), (1, "front"), (3, "side"), (9, "opposite")):
        for key in (f"Num+{digit}", f"Ctrl+{digit}"):
            shortcut = shortcuts[key]
            assert shortcut.key()[0].key() == getattr(Qt.Key, f"Key_{digit}")
            assert shortcut.context() == Qt.ShortcutContext.WidgetShortcut
            expected = Camera(yaw=view.camera.yaw, pitch=view.camera.pitch)
            expected.set_view(preset)
            shortcut.activated.emit()
            assert (view.camera.yaw, view.camera.pitch) == (expected.yaw, expected.pitch)
    for key in ("H", "Alt+H", "Shift+H"):
        assert shortcuts[key].context() == Qt.ShortcutContext.WidgetShortcut


def test_outliner_item_survives_edit_during_selection(qtbot, document):
    import shiboken6

    panel = Outliner(document)
    qtbot.addWidget(panel)
    item = next(iter(panel.items.values()))
    document.selection_changed.connect(lambda: document.script(document.stage.text + ";edited\n"))
    panel.tree.setCurrentItem(item)
    assert shiboken6.isValid(item)
    qtbot.waitUntil(lambda: not shiboken6.isValid(item))
    assert panel.tree.selectedItems() == [panel.items[next(iter(document.selection))]]


def test_asset_item_survives_reset_during_placement(qtbot, document):
    import shiboken6
    from hbeditor.views.outliner import Assets

    assets = Assets(document)
    qtbot.addWidget(assets)
    initial_project = document.project
    item = assets.item(0)
    assets.itemDoubleClicked.connect(lambda _: document.open(initial_project))
    assets.itemDoubleClicked.emit(item)
    assert shiboken6.isValid(item)
    qtbot.waitUntil(lambda: not shiboken6.isValid(item))


def test_fly_speed(qtbot, monkeypatch, document):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QWheelEvent
    from hbeditor.viewport.widget import FLY_SPEED, FLY_SPEED_RANGE
    view = GLViewport(document)
    qtbot.addWidget(view)
    assert view.fly_speed == FLY_SPEED
    seen = []
    view.fly_speed_changed.connect(seen.append)

    def wheel(notches):
        return QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120 * notches),
                           Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier,
                           Qt.ScrollPhase.NoScrollPhase, False)

    distance = view.camera.distance
    view.navigation = "Fly"
    view.wheelEvent(wheel(1))  # while flying the wheel sets the speed, not the zoom
    assert view.fly_speed == pytest.approx(FLY_SPEED * 1.25) and view.camera.distance == distance
    assert seen == [view.fly_speed]
    view.set_fly_speed(1e6)
    assert view.fly_speed == FLY_SPEED_RANGE[1]
    view.set_fly_speed(10.)

    # movement is fly_speed units per second, independent of zoom; Ctrl slows to a quarter
    view.camera.distance = 500.
    now = [100.]
    monkeypatch.setattr("hbeditor.viewport.widget.monotonic", lambda: now[0])
    for keys, expected in (({Qt.Key.Key_W}, 10.), ({Qt.Key.Key_W, Qt.Key.Key_Control}, 2.5)):
        view.keys = keys
        view.fly_clock = now[0]
        now[0] += .05
        start = view.camera.target.copy()
        view.fly_step()
        assert np.linalg.norm(view.camera.target - start) == pytest.approx(.05 * expected)

    view.navigation = ""
    view.wheelEvent(wheel(1))  # otherwise it still zooms
    assert view.camera.distance < 500.


def test_history_navigation(qtbot):
    from PySide6.QtWidgets import QUndoView
    window = MainWindow()
    qtbot.addWidget(window)
    history = window.findChild(QUndoView)
    doc = window.document
    original = doc.stage.text
    doc.script(original + "; history test\n")
    assert history.stack() == doc.undo
    history.setCurrentIndex(history.model().index(0, 0))
    assert doc.stage.text == original
    history.setCurrentIndex(history.model().index(1, 0))
    assert doc.stage.text.endswith("; history test\n")
    doc.undo.setClean()


def test_camera_bookmarks(qtbot, tmp_path):
    from hbeditor.io.project import load_project, save_project
    window = MainWindow()
    qtbot.addWidget(window)
    camera = window.viewport.gl.camera
    camera.yaw = 51
    window.save_bookmark(3)
    camera.yaw = 90
    window.recall_bookmark(3)
    assert camera.yaw == 51
    path = tmp_path / "views.hbproj"
    save_project(path, window.document.project, window.editor_state())
    project, state = load_project(path)
    assert project.bookmarks == window.document.project.bookmarks
    window.document.undo.undo()
    assert not window.document.project.bookmarks


def test_ruler(qtbot, document, monkeypatch):
    from hbeditor.viewport.measure import ball_diameter, readout
    view = GLViewport(document)
    qtbot.addWidget(view)
    view.tool, view.snap = "Measure", True
    hits = iter(((.13, 8., .2), (.13, 6., .2)))
    monkeypatch.setattr("hbeditor.viewport.raycast.cast", lambda *args: (next(hits), "", None))
    for _ in range(2):
        qtbot.mouseClick(view, Qt.MouseButton.LeftButton)
    lines = readout(*view.measure_points, ball_diameter(None))
    assert "20.0 in" in lines[0] and "2.6 balls" in lines[1]
    assert "vertical (-90.0°)" in lines[2]
    qtbot.keyClick(view, Qt.Key.Key_Escape)
    assert not view.measure_points and not document.undo.count()
