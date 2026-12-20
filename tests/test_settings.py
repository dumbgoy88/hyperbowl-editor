"""Stage settings panel model (needs the original disc Data via HB_DATA)."""
import os
from pathlib import Path

import pytest

from hbeditor.model.settings import clear_setting, physics, read_settings, set_physics, set_setting
from hbeditor.model.stage import Stage
from hbtools.scene import decode

DATA = Path(os.environ.get("HB_DATA", ""))
pytestmark = pytest.mark.skipif(not (DATA / "v5-regalleyscene1.enc").is_file(),
                                reason="set HB_DATA to the original disc Data directory")


def load(name, scene):
    return Stage.parse(decode((DATA / name).read_bytes()).decode("latin-1"), scene)


@pytest.fixture()
def classic():
    return load("v5-regalleyscene1.enc", 1)


@pytest.fixture()
def common():
    return decode((DATA / "v5-commonscenes.enc").read_bytes()).decode("latin-1")


def value(settings, name):
    return next(s for s in settings if s.setting.name == name)


def test_reads_own_and_inherited(classic, common):
    settings = read_settings(classic, common)
    assert (value(settings, "bowl_time").value, value(settings, "bowl_time").inherited) == ("25", "30")
    speed = value(settings, "hyper_ball_speed")
    assert speed.value is None and speed.inherited == "25"


def test_edit_in_place_changes_only_that_token(classic):
    edited = set_setting(classic, "bowl_time", 99)
    before, after = classic.text.splitlines(), edited.text.splitlines()
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert len(before) == len(after) and len(changed) == 1
    assert changed[0][1].replace("99", "25") == changed[0][0]


def test_override_add_and_clear(classic, common):
    added = set_setting(classic, "hyper_ball_speed", 40)
    assert value(read_settings(added, common), "hyper_ball_speed").value == "40.0"
    assert added.text.rstrip("\r\n\xff ").endswith("parameter\t1\thyper_ball_speed\t40.0")
    cleared = clear_setting(added, "hyper_ball_speed")
    assert value(read_settings(cleared, common), "hyper_ball_speed").value is None


def test_physics_edit(classic):
    record, values = physics(classic)
    assert values == ("20", ".1", ".8")
    _, after = physics(set_physics(classic, 0, 35))
    assert after == ("35", ".1", ".8")


def test_settings_dock_edits_through_undo(qtbot, tmp_path):
    import shutil
    import shiboken6
    from PySide6.QtCore import Qt
    from hbeditor.model.backend import BACKENDS
    from hbeditor.views.window import MainWindow
    data = tmp_path / "Data"
    data.mkdir()
    for name in ("level1.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, data / name)
    window = MainWindow()
    qtbot.addWidget(window)
    window.workflow.confirm_discard = lambda: True
    window.document.open(BACKENDS["native"].open_stage(data, 1))
    from PySide6.QtWidgets import QSpinBox
    spin = next(w for w in window.settings.findChildren(QSpinBox) if w.suffix() == " s")
    assert spin.value() == 25
    spin.setValue(60)
    qtbot.keyClick(spin, Qt.Key.Key_Return)
    assert shiboken6.isValid(spin)
    assert "bowl_time" in window.document.stage.text and "\t60" not in window.document.stage.text
    assert value(read_settings(window.document.stage), "bowl_time").value == "60"
    window.document.undo.undo()
    assert value(read_settings(window.document.stage), "bowl_time").value == "25"


def test_camera_turns_checkbox_writes_lock_forward_inverted(qtbot, tmp_path):
    import shutil
    from PySide6.QtWidgets import QCheckBox
    from hbeditor.model.backend import BACKENDS
    from hbeditor.views.window import MainWindow
    data = tmp_path / "Data"
    data.mkdir()
    for name in ("level1.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, data / name)
    window = MainWindow()
    qtbot.addWidget(window)
    window.workflow.confirm_discard = lambda: True
    window.document.open(BACKENDS["native"].open_stage(data, 1))
    assert value(read_settings(window.document.stage), "lock_forward").value == "1"  # Classic: camera locked
    box = next(w for w in window.settings.findChildren(QCheckBox))
    assert not box.isChecked()
    box.setChecked(True)  # "Camera turns with the ball"
    assert value(read_settings(window.document.stage), "lock_forward").value == "0"
