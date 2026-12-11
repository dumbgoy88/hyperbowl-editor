from PySide6.QtCore import QSettings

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
    import numpy as np
    from PySide6.QtCore import QPointF
    from hbeditor.viewport.gizmo import Drag

    window = MainWindow()
    qtbot.addWidget(window)
    view = window.viewport.gl
    from hbeditor.model.meshes import Instance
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
    import numpy as np
    from PySide6.QtCore import QPointF
    from hbeditor.model.meshes import Instance
    from hbeditor.viewport.camera import transform
    from hbeditor.viewport.gizmo import Drag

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
