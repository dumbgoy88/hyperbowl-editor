"""Main window composition and application shortcuts."""
from dataclasses import replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSettings, QSize, QTimer, QUrl, Qt, Slot
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDockWidget, QDoubleSpinBox, QInputDialog, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QPlainTextEdit, QPushButton, QTabWidget, QToolBar,
    QUndoView,
)

from ..commands.document import Document
from ..model.backend import Project
from ..model.demo import template
from ..model.spawn import spawn_check
from ..model.prefabs import STAGES
from ..model.stage import Diagnostic, is_script
from ..viewport.widget import Viewport
from .help import GUIDE, REPORT, START, shortcuts_html, show_help
from .icons import icon
from .inspector import Inspector
from .settings import SettingsPanel
from .outliner import Assets, Outliner
from .prefabs import PrefabPanel
from .script import Script
from .theme import STYLE
from .workflow import Workflow

AREA = Qt.DockWidgetArea
GRID_SIZES = [.1, .25, .5, 1., 2., 5., 10., 25., 50., 100.]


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
        self.outliner.frame_requested.connect(lambda: self.viewport.gl.frame())
        self.outliner.menu_requested.connect(self.piece_menu)
        self.assets = Assets(self.document)
        self.inspector = Inspector(self.document, self.note)
        self.script = Script(self.document)
        self.problems = QListWidget()
        self.problems.setWordWrap(True)
        self.problems.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.problems.itemActivated.connect(self.jump_to_problem)
        self.problems.itemClicked.connect(self.select_problem_node)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.activity = QTabWidget()
        self.activity.addTab(self.problems, "Problems")
        self.activity.addTab(self.log, "Log")

        left = self.dock("Outliner", self.outliner, AREA.LeftDockWidgetArea)
        assets = self.dock("Assets", self.assets, AREA.LeftDockWidgetArea)
        self.prefabs = PrefabPanel(self.document)
        self.prefabs.place_requested.connect(self.place_prefab)
        self.viewport.gl.prefab_dropped.connect(self.drop_prefab)
        prefabs = self.dock("Prefabs", self.prefabs, AREA.LeftDockWidgetArea)
        right = self.dock("Properties", self.inspector, AREA.RightDockWidgetArea)
        self.settings = SettingsPanel(self.document)
        settings = self.dock("Stage Settings", self.settings, AREA.RightDockWidgetArea)
        self.tabifyDockWidget(right, settings)
        right.raise_()
        script = self.dock("Stage Script", self.script, AREA.BottomDockWidgetArea)
        problems = self.dock("Activity", self.activity, AREA.BottomDockWidgetArea)
        history = QUndoView(self.document.undo)
        history.setEmptyLabel("Initial state")
        self.dock("Undo History", history, AREA.RightDockWidgetArea).hide()
        self.script_dock = script
        self.splitDockWidget(left, assets, Qt.Orientation.Vertical)
        self.tabifyDockWidget(assets, prefabs)
        prefabs.raise_()
        self.splitDockWidget(script, problems, Qt.Orientation.Horizontal)
        self.resizeDocks([script, problems], [540, 315], Qt.Orientation.Horizontal)
        self.resizeDocks([left, right], [290, 315], Qt.Orientation.Horizontal)
        self.resizeDocks([left, assets, script], [380, 360, 205], Qt.Orientation.Vertical)
        self.build_actions()
        self.default_layout = self.saveState()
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
            ("New Blank Map", workflow.new_blank, "Ctrl+N"),
            ("New Map from Lane…", workflow.open_stage, "Ctrl+Shift+N"),
            ("Open Project…", workflow.open_project, "Ctrl+O"),
            ("New Demo Lane (editor template)", workflow.new, None),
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
        file.addAction(self.action("Import Model…", self.import_model, "Ctrl+I"))
        file.addAction(self.action("Export Scale Reference (Ball and Pins)…", self.export_scale_reference))
        file.addSeparator()
        file.addAction(self.action("Preferences…", workflow.preferences))
        file.addSeparator()
        file.addAction(self.action("Quit", self.close, "Ctrl+Q"))

        edit = self.menuBar().addMenu("&Edit")
        undo = self.document.undo.createUndoAction(self, "Undo")
        redo = self.document.undo.createRedoAction(self, "Redo")
        undo.setShortcuts([QKeySequence("Ctrl+Z")])
        redo.setShortcuts([QKeySequence("Ctrl+Shift+Z"), QKeySequence("Ctrl+Y")])
        edit.addActions([undo, redo])
        edit.addSeparator()
        edit.addAction(self.action("Copy", self.copy, "Ctrl+C"))
        edit.addAction(self.action("Paste", self.paste, "Ctrl+V"))
        edit.addAction(self.action("Duplicate Selection", self.duplicate, "Ctrl+D"))
        edit.addAction(self.action("Duplicate Array…", self.duplicate_array, "Ctrl+Shift+D"))
        edit.addAction(self.action("Delete Selection", self.delete, "Delete"))
        edit.addSeparator()
        edit.addAction(self.action("Drop to Floor", self.drop_to_floor, "End"))
        edit.addAction(self.action("Scale with Mouse  (S in the 3D view)", self.scale_with_mouse))
        edit.addSeparator()
        edit.addAction(self.action("Ball Skin…", self.ball_skin))
        edit.addAction(self.action("Reset Transform", self.reset_transform))
        edit.addAction(self.action("Restore All Removed Geometry", self.restore_removed))
        edit.addSeparator()
        edit.addAction(self.action("Select All", self.select_all, "Ctrl+A"))
        edit.addAction(self.action("Select All Script Commands", self.select_all_commands))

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

        self.bookmark_menu = view.addMenu("Bookmarks")
        self.bookmark_menu.aboutToShow.connect(self.populate_bookmarks)
        for slot in range(1, 10):
            for prefix, callback in (("Ctrl+Alt", self.save_bookmark), ("Alt", self.recall_bookmark)):
                shortcut = QShortcut(QKeySequence(f"{prefix}+{slot}"), viewport)
                shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
                shortcut.activated.connect(lambda n=slot, fn=callback: fn(n))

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
        view.addAction(self.action("Grid Size…", self.grid_dialog))
        backs = self.action("Show Back Faces", self.toggle_back_faces)
        backs.setCheckable(True)
        backs.setToolTip("The game hides the back of every polygon; show them anyway (e.g. to find flipped faces)")
        view.addAction(backs)
        self.back_faces = backs
        markers = self.action("Show Empty Points", self.toggle_markers)
        markers.setCheckable(True)
        markers.setToolTip("Show the orange markers of empty points and lights (invisible in the game)")
        view.addAction(markers)
        self.markers = markers
        view.addSeparator()
        panels = view.addMenu("Panels")
        for dock in self.findChildren(QDockWidget):
            panels.addAction(dock.toggleViewAction())
        view.addAction(self.action("Reset Panel Layout", lambda: self.restoreState(self.default_layout)))

        game = self.menuBar().addMenu("&Game")
        install = self.action("Install && Play…", workflow.install, "F5")
        game.addAction(install)
        game.addAction(self.action("Restore Originals…", workflow.restore))
        game.addSeparator()
        patches = {}
        for name, label, tip in (
            ("seamless_camera", "Seamless Camera Turning (Patches the Game)",
             "For stages where the camera turns with the ball: keep turning smoothly all the way round instead "
             "of swinging back at straight backwards."),
            ("xinput", "Controller Support (Patches the Game)",
             "The left stick of an Xbox-style (XInput) controller rolls the ball, like the trackball or mouse."),
        ):
            action = self.action(label, lambda on, name=name: workflow.set_exe_patch(name, on))
            action.setCheckable(True)
            action.setToolTip(tip)
            game.addAction(action)
            patches[name] = action
        self.seamless_camera = patches["seamless_camera"]
        self.controller_support = patches["xinput"]

        labels = {name: action.text() for name, action in patches.items()}

        def show_game_menu() -> None:
            for name, action in patches.items():
                version = workflow.exe_patch_version(name)
                action.setEnabled(version is not None)
                action.blockSignals(True)
                action.setChecked(version == 1)  # an older version shows unticked: ticking updates it
                action.blockSignals(False)
                action.setText(labels[name] + (" — Update Available" if version and version > 1 else ""))

        game.aboutToShow.connect(show_game_menu)

        helps = self.menuBar().addMenu("&Help")
        helps.addAction(self.action("Getting Started", lambda: show_help(self, "Getting started", START)))
        helps.addAction(self.action("Keyboard Shortcuts",
                                    lambda: show_help(self, "Keyboard shortcuts", shortcuts_html()), "F1"))
        helps.addSeparator()
        helps.addAction(self.action("Online Guide", lambda: QDesktopServices.openUrl(QUrl(GUIDE))))
        helps.addAction(self.action("Report a Problem", lambda: QDesktopServices.openUrl(QUrl(REPORT))))

        # In the menu bar's corner, so it is never pushed off a narrow window's toolbar.
        play = QPushButton("  Install && Play")
        play.setObjectName("primary")
        play.setIcon(icon("play", "#ffffff"))
        play.setToolTip("Put this lane in the game and start it (F5). The game's files are backed up first.")
        play.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        play.clicked.connect(install.trigger)
        self.menuBar().setCornerWidget(play)
        self.play_button = play  # the menu bar doesn't keep it alive

        toolbar = QToolBar("Editor", self)
        toolbar.setObjectName("Editor toolbar")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(18, 18))
        self.addToolBar(toolbar)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

        def icon_only(action, name):
            action.setIcon(icon(name))
            toolbar.addAction(action)
            toolbar.widgetForAction(action).setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        icon_only(save, "save")
        save.setToolTip("Save the project (Ctrl+S)")
        icon_only(undo, "undo")
        icon_only(redo, "redo")
        toolbar.addSeparator()
        self.tools = QActionGroup(self)
        for label, key, use in (("Move", "W", "Drag the arrows to move the selection"),
                                ("Rotate", "E", "Drag the rings to turn the selection"),
                                ("Scale", "R", "Drag the handles to resize the selection"),
                                ("Measure", "M", "Click two points to see the distance and slope")):
            action = QAction(icon(label.lower()), label, self.tools)
            action.setToolTip(f"{use} ({key})")
            action.setCheckable(True)
            action.setChecked(label == "Move")
            action.triggered.connect(lambda checked=False, tool=label: self.set_tool(tool))
            toolbar.addAction(action)
        viewport.tool_requested.connect(self.choose_tool)
        icon_only(frame, "frame")
        frame.setToolTip("Go to the selection (F)")
        toolbar.addSeparator()
        self.snap = QAction(icon("snap"), "Snap", self)
        self.snap.setCheckable(True)
        self.snap.setToolTip("Snap movement and placement to the grid size, scale factors to 0.1, rotation to the chosen angle")
        self.snap.toggled.connect(self.set_snap)
        toolbar.addAction(self.snap)
        self.grid_size = QComboBox()
        self.grid_size.setToolTip("Grid size: the spacing of the finest grid lines and the snap step for moving")
        for size in GRID_SIZES:
            self.grid_size.addItem(f"Grid {size:g}", size)
        self.grid_size.setCurrentIndex(GRID_SIZES.index(1.))
        self.grid_size.currentIndexChanged.connect(
            lambda index: self.viewport.gl.set_grid(size=self.grid_size.itemData(index)))
        toolbar.addWidget(self.grid_size)
        self.angle = QComboBox()
        self.angle.setToolTip("Rotation snap angle (Snap or Shift during a rotate drag)")
        settings = QSettings()
        for step in (1, 5, 15, 30, 45, 90):
            self.angle.addItem(f"{step}°", step)
        index = self.angle.findText(f"{settings.value('viewport/rotation_step', 15)}°")
        self.angle.setCurrentIndex(index if index >= 0 else self.angle.findData(15))
        self.viewport.gl.rotation_step = self.angle.currentData()

        def change_angle(index):
            self.viewport.gl.rotation_step = self.angle.itemData(index)
            settings.setValue("viewport/rotation_step", self.viewport.gl.rotation_step)

        self.angle.currentIndexChanged.connect(change_angle)
        toolbar.addWidget(self.angle)
        local = QAction("Local axes", self)
        local.setCheckable(True)
        icon_only(local, "axes")
        local.setToolTip("Use the last selected piece’s axes for Move and Scale (L)")

        def set_local(enabled):
            viewport.local_axes = enabled
            viewport.update()

        local.toggled.connect(set_local)
        axes_shortcut = QShortcut(QKeySequence("L"), viewport)
        axes_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        axes_shortcut.activated.connect(local.toggle)
        self.pivot = QComboBox()
        self.pivot.addItems(("Selection centre", "Each origin", "Custom point"))
        self.pivot.setToolTip("Rotation and scale pivot · P then click to place a custom point")
        self.pivot.currentTextChanged.connect(viewport.set_pivot_mode)
        viewport.pivot_requested.connect(self.show_pivot_mode)
        toolbar.addWidget(self.pivot)
        toolbar.addSeparator()
        toolbar.addWidget(self.fly_speed_box())
        self.mode = QComboBox()
        self.mode.addItems(["Textured", "Solid", "Wireframe"])
        self.mode.setToolTip("How the 3D view draws the lane")
        self.mode.currentTextChanged.connect(self.set_mode)
        toolbar.addWidget(self.mode)

        # Text controls consume their standard editing shortcuts before window actions.
        self.viewport.gl.setToolTip("Alt + drag to orbit · Middle drag to pan · Wheel to zoom\n"
                                    "Right drag + WASD to fly (wheel while flying: fly speed) · F to frame selection\n"
                                    "Ctrl or Shift + click to extend selection · Shift to snap a drag")

    def populate_bookmarks(self):
        menu = self.bookmark_menu
        menu.clear()
        save = menu.addMenu("Save current view")
        for slot in range(1, 10):
            save.addAction(f"Slot {slot}   Ctrl+Alt+{slot}", lambda n=slot: self.save_bookmark(n))
        for slot, name, pose in sorted(self.document.project.bookmarks):
            entry = menu.addMenu(f"{slot} · {name}")
            entry.addAction(f"Recall   Alt+{slot}", lambda n=slot: self.recall_bookmark(n))
            entry.addAction("Rename…", lambda n=slot: self.rename_bookmark(n))
            entry.addAction("Delete", lambda n=slot: self.edit_bookmark(n, None, "Delete bookmark"))

    def edit_bookmark(self, slot, entry, label):
        project = self.document.project
        entries = [b for b in project.bookmarks if b[0] != slot]
        if entry:
            entries.append(entry)
        self.document.change(replace(project, bookmarks=tuple(sorted(entries))), label)

    def save_bookmark(self, slot):
        name = next((name for n, name, _ in self.document.project.bookmarks if n == slot), f"View {slot}")
        self.edit_bookmark(slot, (slot, name, self.viewport.gl.camera.pose()), f"Save bookmark {slot}")
        self.note(f"Saved bookmark {slot} · {name}")

    def recall_bookmark(self, slot):
        for n, name, pose in self.document.project.bookmarks:
            if n == slot:
                self.viewport.gl.camera.restore_pose(pose)
                self.viewport.gl.update()
                return

    def rename_bookmark(self, slot):
        for n, name, pose in self.document.project.bookmarks:
            if n == slot:
                text, ok = QInputDialog.getText(self, "Rename bookmark", "Name", text=name)
                if ok and text.strip():
                    self.edit_bookmark(n, (n, text.strip(), pose), "Rename bookmark")
                return

    def fly_speed_box(self) -> QDoubleSpinBox:
        """Fly speed (world units per second): type a value, or turn the wheel while flying. Remembered."""
        from ..viewport.widget import FLY_SPEED, FLY_SPEED_RANGE
        gl, settings = self.viewport.gl, QSettings()
        box = QDoubleSpinBox()
        box.setPrefix("Fly ")
        box.setRange(*FLY_SPEED_RANGE)
        box.setDecimals(1)
        box.setKeyboardTracking(False)
        box.setToolTip("Fly speed in world units per second (1 unit is about 10 inches).\n"
                       "While flying (right mouse held), the wheel changes it; Shift flies ×3, Ctrl ×¼.")
        try:
            saved = float(settings.value("viewport/fly_speed", FLY_SPEED))
        except (TypeError, ValueError):
            saved = FLY_SPEED
        gl.set_fly_speed(saved)
        box.setValue(gl.fly_speed)
        box.valueChanged.connect(gl.set_fly_speed)

        def changed(speed: float) -> None:
            settings.setValue("viewport/fly_speed", speed)
            box.blockSignals(True)
            box.setValue(speed)
            box.blockSignals(False)
        gl.fly_speed_changed.connect(changed)
        self.fly_speed = box
        return box

    def choose_tool(self, name: str) -> None:
        """Pick a tool as if its toolbar button was clicked."""
        next(action for action in self.tools.actions() if action.text() == name).trigger()

    def show_pivot_mode(self, mode: str) -> None:
        """The viewport changed the pivot itself (P, Esc): only the box needs to follow."""
        self.pivot.blockSignals(True)
        self.pivot.setCurrentText(mode)
        self.pivot.blockSignals(False)

    def piece_menu(self, position) -> None:
        """Right-click in the Outliner."""
        menu = QMenu(self)
        gl, pieces = self.viewport.gl, bool(self.document.selected_nodes())
        for label, slot, usable in (
            ("Go To", lambda: gl.frame(), pieces), ("Hide", gl.hide_selected, pieces),
            ("Show Only This", gl.isolate_selected, pieces), ("Unhide All", gl.unhide_all, bool(gl.hidden_ids)),
            (None, None, None),
            ("Duplicate", self.duplicate, True), ("Drop to Floor", self.drop_to_floor, pieces),
            ("Reset Transform", self.reset_transform, pieces), ("Delete", self.delete, True),
        ):
            if label is None:
                menu.addSeparator()
            else:
                menu.addAction(label, slot).setEnabled(usable)
        menu.exec(position)
        menu.deleteLater()

    def set_tool(self, name: str) -> None:
        self.viewport.gl.tool = name
        self.viewport.gl.update()

    def set_grid_size(self, size: float) -> None:
        index = self.grid_size.findData(size)
        if index < 0:
            self.grid_size.addItem(f"Grid {size:g}", size)
            index = self.grid_size.count() - 1
        self.grid_size.setCurrentIndex(index)
        self.viewport.gl.set_grid(size=size)

    def grid_dialog(self) -> None:
        from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout
        gl = self.viewport.gl
        dialog = QDialog(self)
        dialog.setWindowTitle("Grid")
        form = QFormLayout(dialog)
        size = QDoubleSpinBox()
        size.setRange(.01, 1000.)
        size.setDecimals(2)
        size.setValue(gl.grid_size)
        size.setSuffix(" units")
        form.addRow("Cell size (snap step)", size)
        auto = QCheckBox("Fit the open stage")
        auto.setChecked(gl.grid_extent is None)
        form.addRow("Grid extent", auto)
        extent = QDoubleSpinBox()
        extent.setRange(10., 100000.)
        extent.setDecimals(0)
        extent.setSuffix(" units from the centre")
        extent.setValue(gl.grid_extent or (gl.renderer.grid_extent if gl.renderer else 500.))
        extent.setEnabled(not auto.isChecked())
        auto.toggled.connect(lambda checked: extent.setEnabled(not checked))
        form.addRow("", extent)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            gl.set_grid(extent=None if auto.isChecked() else extent.value())
            self.set_grid_size(round(size.value(), 4))

    def toggle_back_faces(self) -> None:
        gl = self.viewport.gl
        gl.back_faces = self.back_faces.isChecked()
        if gl.renderer is not None:
            gl.renderer.cull = not gl.back_faces
            gl.update()

    def set_snap(self, enabled: bool) -> None:
        self.viewport.gl.snap = enabled

    def set_mode(self, mode: str) -> None:
        self.viewport.gl.mode = mode
        self.viewport.gl.update()

    NODE_CLIPBOARD = "hbeditor-objects:"

    def copy(self) -> None:
        """Ctrl+C: selected objects (pasted with Ctrl+V where the mouse points), else script commands as text."""
        if nodes := self.document.selected_nodes():
            # An id is a place in the lane, which another piece can take over after a delete: remember names too.
            self.copied_nodes = {key: item.label for key, item in nodes.items()}
            self.copied_from = self.document.provider
            QApplication.clipboard().setText(f"{self.NODE_CLIPBOARD}{len(nodes)}")
            self.note(f"Copied {len(nodes)} object{'s' * (len(nodes) != 1)}. Ctrl+V pastes where the mouse points.")
        elif text := self.document.copy():
            QApplication.clipboard().setText(text)

    def paste_point(self):
        """The surface under the mouse when it's over the 3D view, else where the camera looks."""
        gl = self.viewport.gl
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QCursor
        local = QPointF(gl.mapFromGlobal(QCursor.pos()))
        if gl.isVisible() and gl.rect().contains(local.toPoint()):
            if (hit := gl.surface(local)) is not None:
                return hit
        return self.view_point()

    def paste(self) -> None:
        text = QApplication.clipboard().text()
        if not text.startswith(self.NODE_CLIPBOARD):
            if is_script(text):
                self.document.paste(text)
            else:
                self.note("Nothing to paste: copy an object first (Ctrl+C).")
            return
        keys = []
        if getattr(self, "copied_from", None) is self.document.provider:
            now = {item.label: key for key, item in self.document.node_items().items()}
            keys = [key if (item := self.document.node_items().get(key)) and item.label == label else now.get(label)
                    for key, label in self.copied_nodes.items()]
            keys = [key for key in keys if key]
        from ..viewport.raycast import instance_bounds
        by_id = {item.id: item for item in self.document.instances()}
        bounds = [b for k in keys if k in by_id and (b := instance_bounds(self.document, by_id[k])) is not None]
        offset = (0., 0., 0.)
        if bounds:
            lo = np.min([b[0] for b in bounds], axis=0)
            hi = np.max([b[1] for b in bounds], axis=0)
            base = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
            offset = tuple(float(v) for v in np.asarray(self.paste_point()) - base)
        pasted = self.document.paste_nodes(keys, offset)
        self.note(f"Pasted {len(pasted)} object{'s' * (len(pasted) != 1)}." if pasted
                  else "Nothing to paste: the copied objects are no longer in this map.")

    def duplicate(self) -> None:
        if self.document.selected_nodes():
            self.document.duplicate_nodes()
            return
        self.document.paste(self.document.copy(), "Duplicate selection")

    def ball_skin(self) -> None:
        """Wrap a picture around the player's ball (Edit > Ball Skin…)."""
        if not self.ensure_stage("Ball skins"):
            return
        sources = getattr(self.document.provider, "sources", None)
        if sources is None:
            self.note("This stage has no game files to take the ball from.")
            return
        from .ball_skin import BallSkinDialog
        dialog = BallSkinDialog(self, sources.common, self.document.project.ball_skin)
        if dialog.exec():
            skin = dialog.skin()
            if skin != self.document.project.ball_skin:
                self.document.set_ball_skin(skin)
                self.note("Ball skin set. It's written to common.dat when you Install." if skin
                          else "Ball skin removed.")

    def common_pack(self):
        """The game's common.dat (ball and pins) when a stage with game files is open, else None."""
        sources = getattr(self.document.provider, "sources", None)
        try:
            return sources.common if sources is not None else None
        except (OSError, ValueError):
            return None

    def import_model(self) -> None:
        """File > Import Model…: an OBJ/glTF/FBX/COLLADA/STL/PLY model, placed where the camera looks."""
        if not self.ensure_stage("Imported models"):
            return
        from .model_import import ImportDialog, choose_and_load
        loaded = choose_and_load(self)
        if loaded is None:
            return
        model, path = loaded
        dialog = ImportDialog(model, path.name, self.common_pack(), self)
        if not dialog.exec() or dialog.prepared is None:
            return
        from hbtools.importers import pack_model
        try:
            key = self.document.add_import(pack_model(dialog.prepared), path.name, self.view_point(),
                                           dialog.name.text().strip(), dialog.glow.value())
        except (KeyError, ValueError, OSError) as error:
            self.note(f"Couldn't import {path.name}: {error}")
            return
        if key:
            self.viewport.gl.setFocus()
            self.note(f"Imported {path.name}. Move it with the gizmo, End drops it onto the floor.")
        else:
            self.note("This stage has no editable level root.")

    def export_scale_reference(self) -> None:
        """File > Export Scale Reference…: the game's ball and pins as glTF/OBJ, to model against elsewhere."""
        from .model_import import export_reference
        common = self.common_pack()
        path = export_reference(self, common)
        if path is not None:
            kind = "the game's own ball and pins" if common is not None else "look-alike ball and pins (no game files open)"
            self.note(f"Wrote {path.name}: {kind}, 1 unit = 1 game unit (≈ 10 in). Pins stand on 0, bowling towards -Z.")

    def toggle_markers(self) -> None:
        self.viewport.gl.show_markers = self.markers.isChecked()
        self.viewport.gl.update()

    def scale_with_mouse(self) -> None:
        gl = self.viewport.gl
        gl.setFocus()
        if not gl.start_modal_scale():
            self.note("Select something to scale first.")

    def ensure_stage(self, what: str) -> bool:
        """True once a game stage is open; otherwise offer to open one (the demo template can't hold additions)."""
        if self.document.project.backend == "native":
            return True
        from PySide6.QtWidgets import QMessageBox
        answer = QMessageBox.question(
            self, "Open a game stage",
            f"{what} are added to one of the game's lanes, and the Bowling Lane template is only a demo.\n\n"
            "Open a game stage now?", QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Open)
        if answer == QMessageBox.StandardButton.Open:
            self.workflow.open_stage()
        return self.document.project.backend == "native"

    def add_primitive(self, kind: str) -> None:
        """Add a shape at the camera's focus point, resting on the ground plane (y = 0)."""
        if not self.ensure_stage("Shapes"):
            return
        x, _, z = (float(v) for v in self.viewport.gl.camera.target)
        size = (4., .1, 4.) if kind == "plane" else (2., 2., 2.)
        key = self.document.add_primitive(kind, (x, size[1] / 2, z), size)
        self.note(f"Added {kind}. Move it with the gizmo; size and material are in Properties." if key
                  else "This stage has no editable level root.")

    # Prefabs and transform helpers ------------------------------------------------------------
    def view_point(self) -> tuple[float, float, float]:
        """Where the camera looks: the surface at the view centre, else the camera target on y = 0."""
        gl = self.viewport.gl
        from PySide6.QtCore import QPointF
        hit = gl.surface(QPointF(gl.width() / 2, gl.height() / 2)) if gl.width() > 1 else None
        if hit is not None:
            return hit
        x, _, z = (float(v) for v in gl.camera.target)
        return x, 0., z

    def place_prefab(self, scene: int, path: str, label: str) -> None:
        self.drop_prefab(scene, path, label, self.view_point())

    def drop_prefab(self, scene: int, path: str, label: str, position) -> None:
        if not self.ensure_stage("Props"):
            return
        stem = "".join(word.capitalize() for word in label.replace("’", "").split()) if label else ""
        try:
            key = self.document.add_prefab(scene, path, position, stem)
        except (KeyError, OSError, ValueError) as error:
            self.note(f"Couldn't place {label or path}: {error}")
            return
        if key:
            self.viewport.gl.setFocus()
            self.note(f"Placed {label or path}. Move it with the gizmo, End drops it onto the floor.")

    def native_selection(self) -> set[str]:
        return set(self.document.selected_nodes())

    def drop_to_floor(self) -> None:
        from ..viewport.raycast import drop_offsets
        keys = self.native_selection()
        if not keys:
            self.note("Select level geometry to drop it onto the floor.")
            return
        offsets = drop_offsets(self.document, self.viewport.gl.visible_items(), keys)
        if offsets:
            self.document.move_nodes(offsets, "Drop to floor")
        else:
            self.note("Nothing below the selection to drop onto.")

    def reset_transform(self) -> None:
        if keys := self.native_selection():
            self.document.reset_transform(keys)

    def restore_removed(self) -> None:
        count = self.document.restore_geometry()
        self.note(f"Restored {count} removed node(s)." if count else "No removed geometry to restore.")

    def duplicate_array(self) -> None:
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QSpinBox, QWidget
        from ..viewport.raycast import instance_bounds
        keys = self.native_selection()
        if not keys:
            self.note("Select level geometry first (Duplicate Array copies it in a row).")
            return
        items = {i.id: i for i in self.viewport.gl.items}
        width = 2.
        bounds = [b for k in keys if k in items and (b := instance_bounds(self.document, items[k])) is not None]
        if bounds:
            lo = np.min([b[0] for b in bounds], 0)
            hi = np.max([b[1] for b in bounds], 0)
            width = float(round(hi[0] - lo[0] + .5, 1))
        dialog = QDialog(self)
        dialog.setWindowTitle("Duplicate Array")
        form = QFormLayout(dialog)
        count = QSpinBox()
        count.setRange(1, 200)
        count.setValue(4)
        form.addRow("Copies", count)

        def vector(values, low, high):
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            spins = []
            for axis, value in zip("XYZ", values):
                spin = QDoubleSpinBox()
                spin.setRange(low, high)
                spin.setDecimals(2)
                spin.setPrefix(f"{axis} ")
                spin.setValue(value)
                layout.addWidget(spin)
                spins.append(spin)
            return row, spins

        offset_row, offset = vector((width, 0., 0.), -10000, 10000)
        form.addRow("Step offset", offset_row)
        turn_row, turn = vector((0., 0., 0.), -360, 360)
        form.addRow("Step rotation (°)", turn_row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        made = self.document.duplicate_array(count.value(), tuple(s.value() for s in offset),
                                             tuple(s.value() for s in turn))
        self.note(f"Made {len(made)} copies.")

    def delete(self) -> None:
        removed = len(self.document.project.removed_nodes)
        if not self.document.delete_nodes():  # level nodes: added ones are deleted, originals removed
            self.document.delete()
        elif len(self.document.project.removed_nodes) > removed:
            self.note("Removed from the game. The Outliner shows it struck out; select it and use "
                      "Restore geometry in Properties (or Edit > Restore All Removed Geometry) to bring it back.")

    def select_all(self) -> None:
        """Every visible piece of the lane (its script commands only in the demo, which has no pieces)."""
        pieces = set(self.document.node_items())
        if pieces:
            self.document.select({item.id for item in self.viewport.gl.visible_items() if item.id in pieces})
        else:
            self.select_all_commands()

    def select_all_commands(self) -> None:
        self.document.select({record.id for record in self.document.stage.records})

    def validate(self) -> tuple[Diagnostic, ...]:
        self.validation_timer.stop()
        try:
            issues = self.document.backend.validate(self.document.project)
            if advisory := spawn_check(self.document):
                issues = (*issues, advisory)
        except (OSError, ValueError) as error:
            issues = (Diagnostic(0, str(error)),)
        self.script.diagnostics(issues)
        self.problems.clear()
        for issue in issues:
            prefix = f"Line {issue.line} · " if issue.line else ""
            item = QListWidgetItem(f"{prefix}{issue.severity.title()} · {issue.message}", self.problems)
            item.setToolTip(issue.message)
            item.setForeground(QColor({"error": "#ff9ea5", "info": "#b8c9d8"}.get(issue.severity, "#f5cd88")))
            item.setData(Qt.ItemDataRole.UserRole + 1, issue.node_name)
            item.setData(Qt.ItemDataRole.UserRole, issue.line)
        if not issues:
            item = QListWidgetItem("No problems found", self.problems)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
        count = sum(issue.severity != "info" for issue in issues)
        self.activity.setTabText(0, f"Problems ({count})" if count else "Problems")
        return issues

    def select_problem_node(self, item):
        if name := item.data(Qt.ItemDataRole.UserRole + 1):
            self.document.reveal_node(name)

    def jump_to_problem(self, item: QListWidgetItem) -> None:
        line = item.data(Qt.ItemDataRole.UserRole)
        self.select_problem_node(item)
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
        lane = "Demo lane" if project.backend == "demo" else STAGES.get(project.stage.scene_index, "Lane")
        count = len(self.document.selection)
        self.position_label.setText(f"{lane}   ·   {f'{count} selected' if count else 'Nothing selected'}   ")

    def note(self, message: str) -> None:
        self.log.appendPlainText(message)
        self.statusBar().showMessage(message, 8500)

    def editor_state(self) -> dict:
        camera = self.viewport.gl.camera
        keys = [index for index, record in enumerate(self.document.stage.lines) if record.id in self.document.selection]
        return {"camera": camera.pose(),
                "mode": self.mode.currentText(), "tool": self.viewport.gl.tool, "snap": self.snap.isChecked(),
                "grid": [self.viewport.gl.grid_size, self.viewport.gl.grid_extent],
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
        grid = state.get("grid")
        if isinstance(grid, list) and len(grid) == 2:
            size, extent = grid
            if isinstance(size, (int, float)) and size > 0:
                self.set_grid_size(float(size))
            if extent is None or isinstance(extent, (int, float)) and extent > 0:
                self.viewport.gl.set_grid(extent=extent)
        try:
            self.viewport.gl.camera.restore_pose(state.get("camera", []))
        except (TypeError, ValueError):
            pass
        if isinstance(layout := state.get("layout"), str):
            self.restoreState(QByteArray.fromBase64(layout.encode("ascii", errors="ignore")))
        if isinstance(selection := state.get("selection"), list):
            lines = self.document.stage.lines
            self.document.select({lines[index].id for index in selection
                                  if type(index) is int and 0 <= index < len(lines) and lines[index].command})
        self.viewport.gl.update()

    def restore_layout(self) -> None:
        """The window size and panel layout of the last session."""
        settings = QSettings()
        for key, restore in (("window/geometry", self.restoreGeometry), ("window/layout", self.restoreState)):
            if (value := settings.value(key)) is not None:
                restore(value)

    def closeEvent(self, event) -> None:
        if self.workflow.confirm_discard():
            settings = QSettings()
            settings.setValue("window/geometry", self.saveGeometry())
            settings.setValue("window/layout", self.saveState())
            event.accept()
        else:
            event.ignore()
