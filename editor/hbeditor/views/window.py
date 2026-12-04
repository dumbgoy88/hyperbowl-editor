"""Main window composition and application shortcuts."""
from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer, Qt, Slot
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDockWidget, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QPlainTextEdit, QTabWidget, QToolBar,
)

from ..commands.document import Document
from ..model.backend import Project
from ..model.demo import template
from ..model.stage import Diagnostic
from ..viewport.widget import Viewport
from .inspector import Inspector
from .settings import SettingsPanel
from .outliner import Assets, Outliner
from .script import Script
from .theme import STYLE
from .workflow import Workflow

AREA = Qt.DockWidgetArea


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.document = Document(Project(template(), "demo"), self)
        self.workflow = Workflow(self)
        self.resize(1380, 900)
        self.setMinimumSize(870, 640)
        self.setFont(QFont("DejaVu Sans", 9))
        self.setStyleSheet(STYLE)
        self.setDockOptions(self.dockOptions() | self.DockOption.AllowNestedDocks)
        self.setCorner(Qt.Corner.BottomLeftCorner, AREA.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, AREA.RightDockWidgetArea)
        self.viewport = Viewport(self.document)
        self.setCentralWidget(self.viewport)
        self.outliner = Outliner(self.document)
        self.assets = Assets(self.document)
        self.inspector = Inspector(self.document, self.note)
        self.script = Script(self.document)
        self.problems = QListWidget()
        self.problems.itemActivated.connect(self.jump_to_problem)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.activity = QTabWidget()
        self.activity.addTab(self.problems, "Problems")
        self.activity.addTab(self.log, "Log")

        left = self.dock("Outliner", self.outliner, AREA.LeftDockWidgetArea)
        assets = self.dock("Assets", self.assets, AREA.LeftDockWidgetArea)
        right = self.dock("Properties", self.inspector, AREA.RightDockWidgetArea)
        self.settings = SettingsPanel(self.document)
        settings = self.dock("Stage Settings", self.settings, AREA.RightDockWidgetArea)
        self.tabifyDockWidget(right, settings)
        right.raise_()
        script = self.dock("Stage Script", self.script, AREA.BottomDockWidgetArea)
        problems = self.dock("Activity", self.activity, AREA.BottomDockWidgetArea)
        self.script_dock = script
        self.splitDockWidget(left, assets, Qt.Orientation.Vertical)
        self.splitDockWidget(script, problems, Qt.Orientation.Horizontal)
        self.resizeDocks([left, right], [205, 285], Qt.Orientation.Horizontal)
        self.resizeDocks([script, problems], [620, 235], Qt.Orientation.Horizontal)
        self.resizeDocks([left, assets, script], [520, 220, 205], Qt.Orientation.Vertical)
        self.build_actions()
        self.position_label = QLabel()
        self.statusBar().addPermanentWidget(self.position_label)
        self.note("Bowling Lane template loaded.")
        self.document.changed.connect(self.refresh_status)
        self.document.selection_changed.connect(self.refresh_status)
        self.document.undo.cleanChanged.connect(self.refresh_title)
        self.validation_timer = QTimer(self, singleShot=True, interval=175)
        self.validation_timer.timeout.connect(self.validate)
        self.document.changed.connect(lambda: self.validation_timer.start())
        self.validate()
        self.refresh_title()
        self.refresh_status()

    def dock(self, title, widget, area) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        return dock

    def action(self, label, callback, shortcut=None) -> QAction:
        action = QAction(label, self)
        action.triggered.connect(callback)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        self.addAction(action)
        return action

    def build_actions(self) -> None:
        workflow = self.workflow
        file = self.menuBar().addMenu("&File")
        for label, slot, key in (
            ("New Bowling Lane", workflow.new, "Ctrl+N"),
            ("Open Project…", workflow.open_project, "Ctrl+O"),
            ("Open Game Stage…", workflow.open_stage, "Ctrl+Shift+O"),
        ):
            file.addAction(self.action(label, slot, key))
        recent = file.addMenu("Recent Projects")

        def update_recent() -> None:
            recent.clear()
            for path in workflow.recent():
                action = recent.addAction(Path(path).name)
                action.setToolTip(path)
                action.triggered.connect(lambda checked=False, p=path: workflow.open_path(Path(p)))
            if recent.isEmpty():
                recent.addAction("No recent projects").setEnabled(False)

        update_recent()
        recent.aboutToShow.connect(update_recent)
        file.addSeparator()
        save = self.action("Save Project", lambda: workflow.save(), "Ctrl+S")
        file.addAction(save)
        file.addAction(self.action("Save Project As…", lambda: workflow.save(True), "Ctrl+Shift+S"))
        file.addAction(self.action("Export Stage Files…", workflow.export))
        file.addSeparator()
        file.addAction(self.action("Preferences…", workflow.preferences))

        edit = self.menuBar().addMenu("&Edit")
        undo = self.document.undo.createUndoAction(self, "Undo")
        redo = self.document.undo.createRedoAction(self, "Redo")
        undo.setShortcuts([QKeySequence("Ctrl+Z")])
        redo.setShortcuts([QKeySequence("Ctrl+Shift+Z"), QKeySequence("Ctrl+Y")])
        edit.addActions([undo, redo])
        edit.addSeparator()
        edit.addAction(self.action("Copy Selection", self.copy, "Ctrl+C"))
        edit.addAction(self.action("Paste Commands", self.paste, "Ctrl+V"))
        edit.addAction(self.action("Duplicate Selection", self.duplicate, "Ctrl+D"))
        edit.addAction(self.action("Delete Selection", self.delete, "Delete"))
        edit.addAction(self.action("Select All Commands", self.select_all, "Ctrl+A"))

        add = self.menuBar().addMenu("&Add")
        for kind, label, keys in (("box", "Box", "Ctrl+Shift+B"), ("ramp", "Ramp", "Ctrl+Shift+R"),
                                  ("plane", "Plane", "Ctrl+Shift+P"), ("cylinder", "Cylinder", "Ctrl+Shift+Y")):
            add.addAction(self.action(label, lambda _=False, k=kind: self.add_primitive(k), keys))
        view = self.menuBar().addMenu("&View")
        viewport = self.viewport.gl

        def view_action(label, callback, *keys):
            action = view.addAction(label)
            action.triggered.connect(callback)
            for key in keys:
                shortcut = QShortcut(QKeySequence(key), viewport)
                shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
                shortcut.activated.connect(action.trigger)
            return action

        frame = view_action("Frame Selection", lambda: viewport.frame(), "F")
        view_action("Frame All", lambda: viewport.frame(False), "Home")
        view.addSeparator()
        for label, preset, digit in (("Top", "top", 7), ("Front", "front", 1), ("Side", "side", 3),
                                     ("Look from opposite side", "opposite", 9)):
            view_action(label, lambda checked=False, p=preset: viewport.set_view(p),
                        f"Num+{digit}", f"Ctrl+{digit}")
        view.addSeparator()
        view_action("Hide Selected", viewport.hide_selected, "H")
        view_action("Unhide All", viewport.unhide_all, "Alt+H")
        view_action("Isolate Selected", viewport.isolate_selected, "Shift+H")
        view.addSeparator()
        for dock in self.findChildren(QDockWidget):
            view.addAction(dock.toggleViewAction())

        game = self.menuBar().addMenu("&Game")
        install = self.action("Install && Play…", workflow.install)
        game.addAction(install)
        game.addAction(self.action("Restore Originals…", workflow.restore))

        toolbar = QToolBar("Editor", self)
        toolbar.setObjectName("Editor toolbar")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        toolbar.addAction(save)
        toolbar.addActions([undo, redo])
        toolbar.addSeparator()
        self.tools = QActionGroup(self)
        for label in ("Move", "Rotate", "Scale"):
            action = QAction(label, self.tools)
            action.setCheckable(True)
            action.setChecked(label == "Move")
            action.triggered.connect(lambda checked=False, tool=label: self.set_tool(tool))
            toolbar.addAction(action)
        toolbar.addAction(frame)
        self.snap = QAction("Snap", self)
        self.snap.setCheckable(True)
        self.snap.setToolTip("Snap movement and scale to 0.25, rotation to 15°")
        self.snap.toggled.connect(self.set_snap)
        toolbar.addAction(self.snap)
        toolbar.addSeparator()
        self.mode = QComboBox()
        self.mode.addItems(["Textured", "Solid", "Wireframe"])
        self.mode.currentTextChanged.connect(self.set_mode)
        toolbar.addWidget(self.mode)
        toolbar.addSeparator()
        toolbar.addAction(install)

        # Text controls consume their standard editing shortcuts before window actions.
        self.viewport.gl.setToolTip("Alt + drag to orbit · Middle drag to pan · Wheel to zoom\n"
                                    "Right drag + WASD to fly · F to frame selection\n"
                                    "Ctrl or Shift + click to extend selection · Shift to snap a drag")

    def set_tool(self, name: str) -> None:
        self.viewport.gl.tool = name
        self.viewport.gl.update()

    def set_snap(self, enabled: bool) -> None:
        self.viewport.gl.snap = enabled

    def set_mode(self, mode: str) -> None:
        self.viewport.gl.mode = mode
        self.viewport.gl.update()

    def copy(self) -> None:
        if text := self.document.copy():
            QApplication.clipboard().setText(text)

    def paste(self) -> None:
        self.document.paste(QApplication.clipboard().text())

    def duplicate(self) -> None:
        if self.document.selected_nodes():
            self.document.duplicate_nodes()
            return
        self.document.paste(self.document.copy(), "Duplicate selection")

    def add_primitive(self, kind: str) -> None:
        """Add a shape at the camera's focus point, resting on the ground plane (y = 0)."""
        if self.document.project.backend != "native":
            self.note("Open a game stage (File > Open Game Stage) to add shapes.")
            return
        x, _, z = (float(v) for v in self.viewport.gl.camera.target)
        size = (4., .1, 4.) if kind == "plane" else (2., 2., 2.)
        key = self.document.add_primitive(kind, (x, size[1] / 2, z), size)
        self.note(f"Added {kind}. Move it with the gizmo; size and material are in Properties." if key
                  else "This stage has no editable level root.")

    def delete(self) -> None:
        if not self.document.delete_nodes():  # level nodes: only duplicates can be deleted
            self.document.delete()

    def select_all(self) -> None:
        self.document.select({record.id for record in self.document.stage.records})

    def validate(self) -> tuple[Diagnostic, ...]:
        self.validation_timer.stop()
        try:
            issues = self.document.backend.validate(self.document.project)
        except (OSError, ValueError) as error:
            issues = (Diagnostic(0, str(error)),)
        self.script.diagnostics(issues)
        self.problems.clear()
        for issue in issues:
            prefix = f"Line {issue.line} · " if issue.line else ""
            item = QListWidgetItem(f"{prefix}{issue.severity.title()} · {issue.message}", self.problems)
            item.setToolTip(issue.message)
            item.setForeground(QColor("#ff9ea5" if issue.severity == "error" else "#f5cd88"))
            item.setData(Qt.ItemDataRole.UserRole, issue.line)
        if not issues:
            item = QListWidgetItem("No validation issues", self.problems)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
        self.activity.setTabText(0, f"Problems ({len(issues)})")
        return issues

    def jump_to_problem(self, item: QListWidgetItem) -> None:
        line = item.data(Qt.ItemDataRole.UserRole)
        if line:
            self.script_dock.show()
            self.script.goto(line)

    @Slot(bool)
    def refresh_title(self, clean: bool | None = None) -> None:
        path, project = self.workflow.path, self.document.project
        title = path.stem if path else (project.script_name or "Bowling Lane")
        if clean is None:
            clean = self.document.undo.isClean()
        dirty = "" if clean else " •"
        self.setWindowTitle(f"{title}{dirty} — HyperBowl Level Editor")

    def refresh_status(self) -> None:
        project = self.document.project
        backend = "Demo" if project.backend == "demo" else "Game stage"
        self.position_label.setText(f"{backend}   |   Scene {project.stage.scene_index}   |   "
                                    f"{len(self.document.selection)} selected   ")

    def note(self, message: str) -> None:
        self.log.appendPlainText(message)
        self.statusBar().showMessage(message, 8500)

    def editor_state(self) -> dict:
        camera = self.viewport.gl.camera
        keys = [index for index, record in enumerate(self.document.stage.lines) if record.id in self.document.selection]
        return {"camera": [camera.target.tolist(), camera.yaw, camera.pitch, camera.distance],
                "mode": self.mode.currentText(), "tool": self.viewport.gl.tool, "snap": self.snap.isChecked(),
                "selection": keys, "layout": bytes(self.saveState().toBase64()).decode("ascii")}

    def restore_editor_state(self, state: dict) -> None:
        from PySide6.QtCore import QByteArray

        mode, tool = state.get("mode"), state.get("tool")
        if isinstance(mode, str) and self.mode.findText(mode) >= 0:
            self.mode.setCurrentText(mode)
        for action in self.tools.actions():
            if action.text() == tool:
                action.setChecked(True)
                self.set_tool(tool)
        self.snap.setChecked(state.get("snap") is True)
        try:
            target, yaw, pitch, distance = state.get("camera", [])
            values = np.asarray([*target, yaw, pitch, distance], dtype=float)
            if values.shape == (6,) and np.isfinite(values).all() and distance > 0 and abs(pitch) < 90:
                camera = self.viewport.gl.camera
                camera.target = values[:3]
                camera.yaw, camera.pitch, camera.distance = values[3:]
        except (TypeError, ValueError):
            pass
        if isinstance(layout := state.get("layout"), str):
            self.restoreState(QByteArray.fromBase64(layout.encode("ascii", errors="ignore")))
        if isinstance(selection := state.get("selection"), list):
            lines = self.document.stage.lines
            self.document.select({lines[index].id for index in selection
                                  if type(index) is int and 0 <= index < len(lines) and lines[index].command})
        self.viewport.gl.update()

    def closeEvent(self, event) -> None:
        if self.workflow.confirm_discard():
            event.accept()
        else:
            event.ignore()
