"""Object copy/paste, mouse scaling (gizmo + keyboard S), and splitting the lane to reach the backstop."""
import os
from pathlib import Path
import shutil

import numpy as np
import pytest
from PySide6.QtCore import QPointF

from hbeditor.commands.document import Document
from hbeditor.model.backend import BACKENDS
from hbeditor.model.meshes import Instance
from hbeditor.viewport.gizmo import PLANES, UNIFORM, Drag, handles, hit_test

DATA = Path(os.environ.get("HB_DATA", ""))


def instance(scale=(1., 2., 1.)):
    return Instance("a", "box", (0., 0., 0.), (0., 0., 0.), scale)


def project(point):
    return QPointF(100 + point[0] * 50, 100 - point[1] * 50)


def test_gizmo_scale_is_multiplicative_and_uniform():
    drag = Drag("Scale", 0, QPointF(150, 100), np.zeros(3), 1., (instance(),), {})
    drag.update(QPointF(200, 100), project, snap=False)  # handle dragged to twice its length
    assert drag.preview["a"].scale == pytest.approx((2., 2., 1.))
    drag = Drag("Scale", UNIFORM, QPointF(100, 100), np.zeros(3), 1., (instance(),), {})
    drag.update(QPointF(250, 100), project, snap=False)  # 150 px right doubles everything
    assert drag.preview["a"].scale == pytest.approx((2., 4., 2.))
    drag = Drag("Scale", UNIFORM, QPointF(140, 100), np.zeros(3), 1., (instance(),), {}, modal=True)
    drag.update(QPointF(160, 100), project, snap=False)  # keyboard S: 60 px from centre vs 40 px at the start
    assert drag.preview["a"].scale == pytest.approx((1.5, 3., 1.5))
    drag.axis = 1
    drag.update(QPointF(180, 100), project, snap=True)
    assert drag.preview["a"].scale == pytest.approx((1., 4., 1.))


def test_plane_handles_scale_two_axes_and_are_hit_inside():
    paths = handles(np.zeros(3), 2., "Scale", project)
    assert set(paths) == {0, 1, 2, UNIFORM, *PLANES}
    xy = next(k for k, pair in PLANES.items() if pair == (0, 1))
    # the X-Y square spans .32-.52 of the 2-unit handles: (0.84, 0.84) in world is inside it
    assert hit_test(paths, project(np.array((.84, .84, 0.)))) == xy
    assert hit_test(paths, project(np.zeros(3))) == UNIFORM
    drag = Drag("Scale", xy, project(np.array((.84, .84, 0.))), np.zeros(3), 1., (instance(),), {})
    drag.update(drag.start + QPointF(50, -50), project, snap=False)  # one handle length out along X+Y
    assert drag.preview["a"].scale == pytest.approx((2., 4., 1.))
    drag = Drag("Scale", xy, QPointF(140, 100), np.zeros(3), 1., (instance(),), {}, modal=True)
    drag.update(QPointF(160, 100), project, snap=False)  # keyboard S with Shift+Z: X and Y only
    assert drag.preview["a"].scale == pytest.approx((1.5, 3., 1.))


needs_data = pytest.mark.skipif(not (DATA / "level1.dat").is_file(), reason="set HB_DATA to the original disc Data")


@pytest.fixture()
def document(qtbot, tmp_path):
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, target / name)
    return Document(BACKENDS["native"].open_stage(target, 1))


@needs_data
def test_paste_nodes_moves_copies_in_one_undo_step(document):
    key = next(k for k, v in document.node_items().items() if v.label == "towers_front")
    pivot = np.asarray(document.node_items()[key].pivot)
    pasted = document.paste_nodes([key], (5., 0., -3.))
    assert len(pasted) == 1 and document.selection == set(pasted)
    assert np.allclose(document.node_pose(pasted[0]).position, pivot + (5., 0., -3.))
    document.undo.undo()
    assert pasted[0] not in document.node_items()


@needs_data
def test_backstop_can_be_split_out_moved_and_removed(document):
    lane = next(k for k, v in document.node_items().items() if v.label == "lain")
    assert document.can_expand(lane)
    document.expand_node(lane)
    key, item = next((k, v) for k, v in document.node_items().items() if v.label == "back_stop")
    document.move_nodes({key: (0., 0., -2.)}, "Move")
    assert document.node_pose(key).position[2] == pytest.approx(item.pivot[2] - 2.)
    document.select({key})
    assert document.delete_nodes()
    assert item.path in document.project.removed_nodes


@needs_data
def test_enter_in_a_properties_number_box_does_not_crash(qtbot, document):
    """Enter commits the value and rebuilds the panel; the box handling the key must outlive the rebuild."""
    import shiboken6
    from PySide6.QtCore import Qt
    from hbeditor.views.inspector import DecimalInput, Inspector
    inspector = Inspector(document, lambda message: None)
    qtbot.addWidget(inspector)
    inspector.show()
    lane = next(k for k, v in document.node_items().items() if v.label == "lain")
    document.select({lane})
    for value in ("2", "3"):
        box = [b for b in inspector.widget().findChildren(DecimalInput) if b.prefix() == "Z "][-1]
        box.setFocus()
        box.selectAll()
        qtbot.keyClicks(box, value)
        qtbot.keyClick(box, Qt.Key.Key_Return)
        assert shiboken6.isValid(box)  # not deleted while it was still handling the Enter key
        qtbot.wait(10)
        assert document.node_pose(lane).scale[2] == float(value)


@needs_data
def test_node_panel_buttons_survive_their_rebuild(qtbot, document):
    import shiboken6
    from PySide6.QtWidgets import QPushButton
    from hbeditor.views.inspector import Inspector

    inspector = Inspector(document, lambda message: None)
    qtbot.addWidget(inspector)
    lane = next(k for k, v in document.node_items().items() if v.label == "lain")
    document.select({lane})

    def click(label):
        panel = inspector.widget()
        button = next(b for b in panel.findChildren(QPushButton) if b.text() == label)
        button.click()
        assert shiboken6.isValid(button)
        assert inspector.widget() is not panel
        qtbot.waitUntil(lambda: not shiboken6.isValid(button))

    click("Expand into parts")
    document.undo.undo()
    document.move_nodes({lane: (1., 0., 0.)}, "Move")
    click("Reset transform")
    document.remove_geometry({lane})
    document.select({lane})
    click("Restore geometry")
    assert not document.is_removed(lane)


@needs_data
def test_lights_are_flagged_and_the_ball_start_shows_a_ball(document):
    from hbeditor.model.native_mesh import MARKER
    items = {v.label: k for k, v in document.node_items().items()}
    light = items["light-green"]
    assert document.node_kind(light) == "empty"  # a leftover point; the lane's lights are in the .lgt
    document.set_node_edits({document.node_items()[light].path: document.node_pose(light).__class__(
        document.node_items()[light].path, (0., 4., -12.), (0., 0., 0.), (8., 50., 16.))}, "Scale")
    shown = next(i for i in document.instances() if i.id == light)
    assert shown.scale == (1., 1., 1.)  # a light has no shape in the game: the marker doesn't grow
    ball = document.provider.meshes(items["real_ball"])
    assert ball and ball[0] is not MARKER and document.node_kind(items["real_ball"]) == ""
