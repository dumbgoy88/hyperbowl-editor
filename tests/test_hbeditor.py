"""Regression coverage for the editor without game data or external writes."""
import sys
from pathlib import Path

import pytest

# This checkout also runs the standalone format tests with PYTHONPATH=tools.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "editor"))

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QLineEdit
import numpy as np

from hbeditor.commands.document import Document, normalized
from hbeditor.io.install import install_files, latest_backup, restore_files
from hbeditor.io.project import load_project, save_project
from hbeditor.model.backend import BACKENDS, Project
from hbeditor.model.demo import template
from hbeditor.model.native_scene import XOR
from hbeditor.model.stage import Stage
from hbeditor.viewport.gizmo import Drag
from hbeditor.views.window import MainWindow


@pytest.fixture
def window(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    window = MainWindow()
    qtbot.addWidget(window)
    window.workflow.confirm_discard = lambda: True
    return window


def test_script_and_property_share_undo(window, qtbot):
    import shiboken6

    stage = window.document.stage
    ball = next(record for record in stage.records if record.label == "Bowling_Ball")
    window.document.select({ball.id})
    field = window.inspector.findChildren(QLineEdit)[0]
    field.setFocus()
    field.selectAll()
    qtbot.keyClicks(field, "Practice_Ball")
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert "entity Practice_Ball Ball" in window.script.toPlainText()
    qtbot.waitUntil(lambda: window.outliner.items[ball.id].text(0) == "Practice_Ball")

    window.script.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClicks(window.script, ";note")
    assert window.document.stage.text.endswith(";note")
    assert window.document.undo.count() == 2
    text_document = window.script.document()
    qtbot.keyClick(window.script, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert shiboken6.isValid(window.script) and shiboken6.isValid(text_document)
    assert window.document.stage.text.endswith("pins.wav\n")
    qtbot.keyClick(window.script, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert shiboken6.isValid(window.script) and shiboken6.isValid(text_document)
    assert window.script.toPlainText().endswith(";note")
    window.document.undo.undo()
    window.document.undo.undo()
    assert window.script.toPlainText() == normalized(stage.text)


def test_script_diagnostics_ship_back_to_lines(window):
    window.script.setPlainText("entity Example Block Dynamic 0 bad\n")
    diagnostics = window.validate()
    assert len(diagnostics) == 1 and diagnostics[0].line == 1
    assert window.script.extraSelections()[0].cursor.blockNumber() == 0
    assert "requires" in window.problems.item(0).text()
    window.document.undo.undo()
    assert not window.validate()


def test_multi_selection_edit_and_paste(window, qtbot):
    document = window.document
    pins = [record for record in document.stage.records if record.label in ("Pin_01", "Pin_02")]
    ids = {pin.id for pin in pins}
    document.select(ids)
    field, offset, _ = pins[0].parameters()[2]
    position, start, _ = pins[0].parameters()[3]
    before_positions = {pin.id: position.decode(pin.parameters()[3][2]) for pin in pins}
    document.set_component(ids, position, start, 1, 2.5)
    for pin in pins:
        actual = position.decode(document.stage.get(pin.id).parameters()[3][2])
        before = before_positions[pin.id]
        assert actual == (before[0], 2.5, before[2])
    document.set_field(ids, field, offset, "Prop")
    assert all(" Prop " in document.stage.get(pin.id).raw for pin in pins)
    document.paste(document.copy(), "Duplicate selection")
    assert {document.stage.get(key).label for key in document.selection} == {"Pin_01_2", "Pin_02_2"}
    document.delete()
    assert len(document.selection) == 0
    document.undo.undo()
    assert len(document.selection) == 2
    document.undo.undo()
    assert document.selection == ids
    document.undo.undo()
    assert all(" Dynamic " in document.stage.get(pin.id).raw for pin in pins)


def test_geometry_view_and_asset_drop_model(window, qtbot):
    window.show()
    qtbot.waitUntil(lambda: window.viewport.gl.isValid() or
                    window.viewport.stack.currentWidget() is window.viewport.message)
    with qtbot.waitSignal(window.document.changed):
        window.document.place("Block", (2., 0., 1.))
    assert next(item for item in window.viewport.gl.items if item.id in window.document.selection).position == (2., 0., 1.)
    window.document.undo.undo()
    assert len(window.viewport.gl.items) == 15


def test_gl_pick_and_buffers_when_context_available(window, qtbot):
    window.show()
    viewport = window.viewport.gl
    qtbot.waitUntil(lambda: viewport.renderer is not None or
                    window.viewport.stack.currentWidget() is window.viewport.message)
    if not viewport.renderer:
        pytest.skip("Qt platform did not provide a core OpenGL context")
    ball = next(item for item in viewport.items if item.model == "Ball")
    point = viewport.project(np.asarray(ball.position), viewport.view_matrix())
    assert viewport.pick(point) == ball.id
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=point.toPoint())
    assert window.document.selection == {ball.id}
    assert len(viewport.renderer.buffers["Pin"]) == 1


@pytest.mark.parametrize(("tool", "attribute", "delta", "expected"), [
    ("Move", "position", QPointF(28, 0), .25),
    ("Rotate", "rotation", QPointF(-100, 100), 90.),
    ("Scale", "scale", QPointF(28, 0), 1.3),  # scale multiplies, snapped to 0.1 steps
])
def test_gizmo_preview_snaps(window, tool, attribute, delta, expected):
    item = next(item for item in window.viewport.gl.items if item.model == "LaneDeck")
    drag = Drag(tool, 0 if tool != "Rotate" else 2, QPointF(100, 0), np.zeros(3), 1., (item,), {})
    drag.update(drag.start + delta, lambda point: QPointF(point[0] * 100, point[1] * 100), snap=True)
    assert getattr(drag.preview[item.id], attribute)[drag.axis] == expected


def test_project_round_trip_and_native_bytes(tmp_path):
    original = b"; original\r\ndeclare_scene 5\r\nmessage Forest\n \xff"
    data = tmp_path / "Data"
    data.mkdir()
    name = "v5-forestscene3.enc"
    (data / name).write_bytes(original.translate(XOR))
    backend = BACKENDS["native"]
    project = backend.open_stage(data, 3)
    assert project.stage.scene_index == 5
    path = tmp_path / "Forest.hbproj"
    save_project(path, project, {"mode": "Solid"})
    loaded, state = load_project(path)
    assert loaded.stage.text == original.decode("latin-1")
    assert state == {"mode": "Solid"}
    assert backend.export(loaded) == {name: original.translate(XOR)}

    document = Document(loaded)
    document.script(normalized(document.stage.text).replace("message Forest", "message Woods"))
    assert document.stage.text == original.decode("latin-1").replace("message Forest", "message Woods")
    assert not backend.validate(document.project)
    document.paste("message Another line")
    assert document.stage.text.endswith("message Another line\r\n \xff")


def test_install_backup_restore_uses_temp_directory(tmp_path):
    data = tmp_path / "Data"
    data.mkdir()
    existing = data / "Stage.enc"
    existing.write_bytes(b"original")
    backup_root = tmp_path / "backups"
    backup = install_files(data, {"stage.enc": b"modified", "new.enc": b"new file"}, backup_root)
    assert latest_backup(data, backup_root) == backup
    assert existing.read_bytes() == b"modified"
    assert (backup / "originals" / existing.name).read_bytes() == b"original"
    assert (data / "new.enc").exists()
    restore_files(data, backup)
    assert existing.read_bytes() == b"original"
    assert not (data / "new.enc").exists()
    assert latest_backup(data, backup_root) is None
    with pytest.raises(ValueError):
        install_files(data, {"../bad": b"rejected"}, backup_root)


def test_install_failure_rolls_back(tmp_path, monkeypatch):
    from hbeditor.io import install

    data = tmp_path / "Data"
    data.mkdir()
    pair = data / "pair.enc"
    pair.write_bytes(b"original")
    write = install.atomic_write

    def failure(path, content, mode=None):
        if path.name == "failed.enc":
            raise OSError("write interrupted")
        write(path, content, mode)

    monkeypatch.setattr(install, "atomic_write", failure)
    with pytest.raises(OSError, match="interrupted"):
        install_files(data, {"pair.enc": b"updated", "failed.enc": b"failed"}, tmp_path / "backups")
    assert pair.read_bytes() == b"original"


def test_demo_project_requires_no_game_files(tmp_path):
    project = Project(template(), "demo")
    path = tmp_path / "Demo.hbproj"
    save_project(path, project, {})
    loaded, _ = load_project(path)
    assert loaded.stage.text == project.stage.text
    assert loaded.data_dir is None
    assert BACKENDS["demo"].export(loaded)["demo.stage.txt"].decode() == loaded.stage.text
