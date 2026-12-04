import json

from hbeditor.model.demo import template
from hbeditor.model.backend import Project
from hbeditor.views.window import MainWindow


def make_window(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    window = MainWindow()
    qtbot.addWidget(window)
    window.workflow.confirm_discard = lambda: True
    return window


def test_autosave_only_when_dirty(qtbot, monkeypatch, tmp_path):
    window = make_window(qtbot, monkeypatch, tmp_path)
    workflow = window.workflow
    workflow.autosave()
    assert not workflow.autosave_path.exists()
    window.document.script(window.document.stage.text + "\n; edited")
    workflow.autosave()
    assert workflow.autosave_path.is_file()
    info = json.loads(workflow.autosave_info_path.read_text())
    assert info["source"] is None
    assert info["pid"] > 0 and info["time"]


def test_save_removes_autosave(qtbot, monkeypatch, tmp_path):
    window = make_window(qtbot, monkeypatch, tmp_path)
    workflow = window.workflow
    window.document.script(window.document.stage.text + "\n; edited")
    workflow.autosave()
    workflow.path = tmp_path / "saved.hbproj"
    assert workflow.save()
    assert not workflow.autosave_path.exists()
    assert not workflow.autosave_info_path.exists()


def test_recovery_restores_script_text(qtbot, monkeypatch, tmp_path):
    window = make_window(qtbot, monkeypatch, tmp_path)
    workflow = window.workflow
    text = window.document.stage.text.replace("pins.wav", "recovered.wav")
    window.document.script(text)
    workflow.autosave()
    info = json.loads(workflow.autosave_info_path.read_text())
    info["pid"] = 99999999
    workflow.autosave_info_path.write_text(json.dumps(info))
    window.document.open(Project(template(), "demo"))
    workflow.recovery_prompt = lambda when: True
    workflow.recover_autosave()
    assert window.document.stage.text == text
    assert not window.document.undo.isClean()
    assert workflow.path is None
