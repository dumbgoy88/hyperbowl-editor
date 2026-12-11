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
