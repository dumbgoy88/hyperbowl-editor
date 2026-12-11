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
