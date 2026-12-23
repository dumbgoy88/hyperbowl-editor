"""Regressions from the December 2026 bug and usability sweep (docs/progress/sweep-2026-12.md)."""
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil

from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QMessageBox
import pytest

from hbeditor.io.install import active_backups, install_files
from hbeditor.io.project import save_project
from hbeditor.model.backend import BACKENDS, Project
from hbeditor.model.demo import template
from hbeditor.model.native_nodes import NodeCopy
from hbeditor.model.stage import Stage, is_script
from hbeditor.views.window import MainWindow

DATA = Path(os.environ.get("HB_DATA", ""))
needs_game = pytest.mark.skipif(not (DATA / "level1.dat").is_file(), reason="set HB_DATA to the original disc Data")


@pytest.fixture
def window(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    window = MainWindow()
    qtbot.addWidget(window)
    window.workflow.confirm_discard = lambda: True
    return window


@pytest.fixture
def lane(window, tmp_path):
    data = tmp_path / "Data"
    data.mkdir()
    for name in ("level1.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, data / name)
    window.workflow.settings.setValue("game/data", str(data))
    window.document.open(BACKENDS["native"].open_stage(data, 1))
    return window


def key_of(document, label):
    return next(key for key, item in document.node_items().items() if item.label == label)


# Editing --------------------------------------------------------------------------------------------
@needs_game
def test_delete_handles_added_original_and_script_together(lane):
    document = lane.document
    box = document.add_primitive("box", (0, 1, 0))
    towers, record = key_of(document, "towers"), document.stage.records[0]
    path, before = document.node_items()[towers].path, document.undo.count()
    document.select({box, towers, record.id})
    lane.delete()
    assert not document.project.node_copies
    assert document.project.removed_nodes == (path,)
    assert document.stage.get(record.id) is None
    assert document.undo.count() == before + 1
    document.undo.undo()
    assert document.project.node_copies and not document.project.removed_nodes and document.stage.get(record.id)


@needs_game
def test_copies_of_a_ghost_piece_are_ghosts(lane):
    document = lane.document
    towers = key_of(document, "towers")
    document.set_solid({towers}, False)
    document.select({towers})
    document.duplicate_nodes()
    assert [document.is_solid(k) for k in document.selection] == [False]
    document.select({towers})
    assert [document.is_solid(k) for k in document.duplicate_array(2, (5, 0, 0))] == [False, False]
    from hbtools import dat
    from hbeditor.model.native_nodes import is_solid
    files = document.backend.export(document.project)
    (lane.workflow.target / "out.dat").write_bytes(files["level1.dat"])
    pack = dat.read_dat(lane.workflow.target / "out.dat", common=lane.workflow.target / "common.dat")
    assert not any(is_solid(pack, path) for path in document.copy_paths())


@needs_game
def test_paste_never_uses_another_piece_or_map(lane):
    document = lane.document
    first = document.add_primitive("box", (0, 1, 0))
    second = document.add_primitive("ramp", (4, 1, 0))
    document.select({second})
    lane.copy()
    document.select({first})
    lane.delete()  # the ramp now has the box's old place in the lane
    lane.paste()
    assert [entry.kind for entry in document.project.node_copies] == ["ramp", "ramp"]
    document.open(BACKENDS["native"].open_stage(lane.workflow.target, 1))
    document.add_primitive("cylinder", (0, 1, 0))
    lane.paste()
    assert len(document.project.node_copies) == 1


def test_paste_ignores_ordinary_text(window):
    before = window.document.stage.text
    QApplication.clipboard().setText("see you at 8?\nhttps://example.com")
    window.paste()
    assert window.document.stage.text == before
    assert is_script("message Hello\n") and not is_script("; only a comment") and not is_script("hello there")


@needs_game
def test_select_all_selects_pieces_not_the_script(lane):
    lane.select_all()
    assert lane.document.selection and lane.document.selection <= set(lane.document.node_items())


@needs_game
def test_mixed_selection_takes_the_first_items_value(lane, qtbot):
    document = lane.document
    keys = [document.add_primitive("box", (x, 1, 0)) for x in (0, 6)]
    document.select(set(keys))
    box = next(s for s in lane.inspector.findChildren(QDoubleSpinBox) if "—" in s.text())
    shown = box.value()
    box.selectAll()
    qtbot.keyClicks(box, f"{shown:g}")
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert {document.node_pose(k).position[0] for k in keys} == {shown}


@needs_game
def test_scale_zero_is_refused(lane, qtbot):
    document = lane.document
    towers = key_of(document, "towers")
    document.select({towers})
    box = lane.inspector.findChildren(QDoubleSpinBox)[6]
    box.selectAll()
    qtbot.keyClicks(box, "0")
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert document.node_pose(towers).scale == (1., 1., 1.) and box.value() == 1


@needs_game
def test_settings_survive_odd_script_values(lane):
    document, panel = lane.document, lane.settings
    index = document.stage.scene_index
    text = document.stage.text.replace("\xff", "")
    document.script(text.replace("\r\n", "\n") + f"\nparameter {index} hyper_ball_speed abc\n")  # half typed
    document.undo.undo()
    document.script(document.stage.text.replace("\r\n", "\n").replace("\xff", "")
                    + f"\nparameter {index} hyper_ball_speed 1.234567\n")
    count = document.undo.count()
    for box in panel.findChildren(QDoubleSpinBox):
        box.editingFinished.emit()  # clicking through a box must not round the lane's value
    assert document.undo.count() == count


# 3D view --------------------------------------------------------------------------------------------
def test_tool_keys_and_pivot_menu(window, qtbot):
    view = window.viewport.gl
    for key, tool in ((Qt.Key.Key_E, "Rotate"), (Qt.Key.Key_R, "Scale"), (Qt.Key.Key_M, "Measure"),
                      (Qt.Key.Key_W, "Move")):
        qtbot.keyClick(view, key)
        assert view.tool == tool
        assert next(a for a in window.tools.actions() if a.isChecked()).text() == tool
    window.pivot.setCurrentText("Custom point")  # chosen with the mouse: the next click places it
    assert view.placing_pivot
    qtbot.keyClick(view, Qt.Key.Key_Escape)
    assert not view.placing_pivot and window.pivot.currentText() == view.pivot_mode == "Selection centre"
    qtbot.keyClick(view, Qt.Key.Key_P)
    assert view.placing_pivot and window.pivot.currentText() == "Custom point"


def test_flying_keeps_w_and_e(window, qtbot):
    view = window.viewport.gl
    view.navigation = "Fly"
    qtbot.keyPress(view, Qt.Key.Key_E)
    assert view.tool == "Move" and Qt.Key.Key_E in view.keys
    view.stop_navigation()


def test_right_click_cancels_a_drag(window, qtbot):
    from hbeditor.viewport.gizmo import Drag
    view = window.viewport.gl
    item = next(i for i in view.items if i.transformable or i.model == "Ball")
    view.drag = Drag("Move", 0, QPointF(5, 5), view.camera.target, 1., (item,), {})
    qtbot.mousePress(view, Qt.MouseButton.RightButton)
    assert view.drag is None and view.navigation == ""


def test_install_button_is_always_in_the_window(window, qtbot):
    window.show()
    window.resize(870, 640)
    qtbot.waitUntil(window.play_button.isVisible)
    corner = window.play_button.mapTo(window, window.play_button.rect().bottomRight())
    assert corner.x() <= window.width() and corner.y() < window.height()


@needs_game
def test_frame_all_skips_the_sky_and_lanes_open_behind_the_ball(lane):
    view = lane.viewport.gl
    assert key_of(lane.document, "sky_group") in view.backdrops()
    view.frame(False)
    assert view.camera.distance < 1500
    view.view_start()
    ball = view.document.node_items()[key_of(lane.document, "real_ball")].pivot
    pins = view.document.node_items()[key_of(lane.document, "a_pin_1_10")].pivot
    assert view.camera.eye[2] > ball[2] > pins[2]


# Files ----------------------------------------------------------------------------------------------
def crashed(window, name, text, time="2026-12-01T10:00:00+00:00", pid=99999999):
    folder = window.workflow.autosave_dir
    folder.mkdir(parents=True, exist_ok=True)
    save_project(folder / f"{name}.hbproj", Project(Stage.parse(text), "demo"), {})
    (folder / f"{name}.json").write_text(json.dumps({"source": None, "time": time, "pid": pid}))
    return folder / f"{name}.hbproj"


def test_recovery_survives_and_old_name_still_works(window):
    old = crashed(window, "autosave", template().text + "; crashed\n")
    window.workflow.recovery_prompt = lambda when: True
    assert window.workflow.recover_autosave()
    assert window.document.stage.text.endswith("; crashed\n")
    assert window.workflow.autosave_path.is_file() and not old.exists()  # saved again before the old copy went


def test_reused_process_id_still_recovers_and_running_editor_is_left_alone(window, monkeypatch):
    from hbeditor.views import workflow
    saved = crashed(window, "autosave-1", template().text + "; mine\n", pid=1)  # alive, but not an editor
    window.workflow.recovery_prompt = lambda when: True
    monkeypatch.setattr(workflow, "editor_running", lambda pid: True)
    assert not window.workflow.recover_autosave() and saved.exists()
    window.workflow.clear_autosave()
    assert saved.exists(), "another editor's autosave isn't ours to clear"
    monkeypatch.undo()
    assert not workflow.editor_running(1)


def test_failed_open_keeps_the_open_map(window, tmp_path):
    window.document.script(window.document.stage.text + "; work\n")
    window.workflow.autosave()
    bad = tmp_path / "bad.hbproj"
    bad.write_text("{}")
    window.workflow.open_path(bad)
    assert window.document.stage.text.endswith("; work\n") and window.workflow.autosave_path.is_file()


@needs_game
def test_open_with_a_missing_piece_keeps_the_open_map(lane, tmp_path):
    project = replace(lane.document.project, node_copies=(NodeCopy("no_such_root/3", "x"),))
    save_project(tmp_path / "broken.hbproj", project, {})
    before = lane.document.project
    lane.workflow.open_path(tmp_path / "broken.hbproj")
    assert lane.document.project is before
    assert "Couldn't open" in lane.log.toPlainText()


@needs_game
def test_project_from_another_computer_uses_this_ones_game(lane, tmp_path):
    away = replace(lane.document.project, data_dir=Path("/home/someone-else/Hyperbowl/Data"))
    save_project(tmp_path / "shared.hbproj", away, {})
    lane.workflow.open_path(tmp_path / "shared.hbproj")
    assert lane.document.project.data_dir == lane.workflow.target
    assert lane.document.node_items()


@needs_game
def test_export_errors_are_reported(lane, monkeypatch, tmp_path):
    monkeypatch.setattr(type(lane.workflow), "outputs", lambda self: {}["Unknown node 'x'"])
    from PySide6.QtWidgets import QFileDialog
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(tmp_path))
    lane.workflow.export()
    lane.workflow.install()
    assert lane.log.toPlainText().count("Unknown node 'x'") == 2


def test_restore_all_goes_back_past_every_install(window, monkeypatch, tmp_path):
    data, backups = tmp_path / "GameData", tmp_path / "backups"
    data.mkdir()
    (data / "level1.dat").write_bytes(b"shipped")
    monkeypatch.setattr(type(window.workflow), "target", property(lambda self: data))
    monkeypatch.setattr(type(window.workflow), "backups", property(lambda self: backups))
    for content in (b"one", b"two", b"three"):
        install_files(data, {"level1.dat": content, "extra.gaf": content}, backups)
    assert len(active_backups(data, backups)) == 3
    window.workflow.restore_all()
    assert (data / "level1.dat").read_bytes() == b"shipped"
    assert not (data / "extra.gaf").exists() and not active_backups(data, backups)
