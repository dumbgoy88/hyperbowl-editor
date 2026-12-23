"""Typed, schema-driven Properties dock."""
from collections.abc import Callable

import numpy as np

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractSpinBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from ..commands.document import Document
from ..model.objects import OBJECT_COMMANDS
from ..model.schema import Field, Value


class Inspector(QScrollArea):
    report_error: Callable[[str], None]

    def __init__(self, document: Document, report_error: Callable[[str], None]) -> None:
        super().__init__()
        self.document = document
        self.report_error = report_error
        self.setWidgetResizable(True)
        self.setMinimumWidth(240)
        self.signature = None
        document.selection_changed.connect(self.refresh)
        document.changed.connect(self.refresh)
        self.refresh()

    def replace_panel(self, panel: QWidget) -> None:
        """Swap in a new panel; the old one is deleted later, since an edit committed from one of its own
        inputs (Enter in a number box) rebuilds the panel while that input is still handling the key."""
        old = self.takeWidget()
        self.setWidget(panel)
        if old is not None:
            old.hide()
            old.deleteLater()

    def refresh(self) -> None:
        selected = [record for record in self.document.stage.records if record.id in self.document.selection]
        nodes = {key: item for key, item in self.document.node_items().items() if key in self.document.selection}
        if nodes and not selected:
            signature = ("nodes", tuple(sorted(nodes)), self.document.project.node_edits,
                         self.document.project.solidity, self.document.project.node_copies,
                         self.document.project.expanded_nodes, self.document.project.texture_edits,
                         self.document.project.removed_nodes)
            if signature != self.signature:
                self.signature = signature
                self.node_panel(nodes)
            return
        signature = tuple(selected)
        if signature == self.signature:
            return
        self.signature = signature
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 12, 10, 12)
        layout.setSpacing(12)
        self.replace_panel(panel)
        if not selected:
            layout.addWidget(self.empty_hint())
            layout.addStretch()
            return
        title = QLabel(selected[0].label if len(selected) == 1 else f"{len(selected)} items selected")
        title.setObjectName("propertyTitle")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        layout.addWidget(title)
        if len(selected) == 1 and selected[0].command in OBJECT_COMMANDS:
            self.object_panel(layout, title, selected[0])
            layout.addStretch()
            return
        commands = {record.command for record in selected}
        if len(commands) == 1:
            self.record_form(layout, selected)
        else:
            layout.addWidget(QLabel("Select commands of the same type to edit them together."))
        layout.addStretch()

    @staticmethod
    def empty_hint() -> QLabel:
        hint = QLabel("Nothing selected.\n\nClick a piece in the 3D view or the Outliner to change it. Shift+click "
                      "selects several.\n\nTo build something new, use the Add menu or drag a prop from Prefabs.")
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        return hint

    def record_form(self, layout: QVBoxLayout, records: list) -> None:
        """Editable fields for records that share one command (multi-edit when several)."""
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)  # narrow dock: label above field
        form.setVerticalSpacing(5)
        layout.addLayout(form)
        ids = {record.id for record in records}
        parameters = [record.parameters() for record in records]
        for column in zip(*parameters):
            field, offset, _ = column[0]
            if any(other != field or index != offset for other, index, _ in column):
                continue
            try:
                decoded = [field.decode(tokens) for _, _, tokens in column]
            except ValueError:
                continue
            mixed = any(value != decoded[0] for value in decoded)
            widget = self.field_widget(field, offset, decoded, mixed, ids)
            if mixed:
                widget.setToolTip("Multiple values. Editing applies the value to the selection.")
            form.addRow(field.name, widget)

    def object_panel(self, layout: QVBoxLayout, title: QLabel, record) -> None:
        """One game object: its object, placement, physics and behaviour lines together."""
        from ..model.objects import SECTION_TITLES, model_name, related_records
        name = record.label
        related = related_records(self.document.stage, name)
        object_line = next((r for r in related if r.command == "object"), None)
        if object_line is not None and len(object_line.tokens) > 2:
            title.setText(f"{name}  ·  {object_line.tokens[2]}")
        reveal = getattr(self.document, "reveal_object", None)
        if reveal and any(r.command == "placement" for r in related):
            button = QPushButton("Show in viewport")
            button.setToolTip("Select the level node this object is placed on (expanding groups as needed).")
            button.clicked.connect(lambda: reveal(name) or self.report_error(f"No level node found for {name}"))
            layout.addWidget(button)
        for line in related:
            heading = QLabel(SECTION_TITLES.get(line.command, line.command))
            heading.setObjectName("propertyTitle")
            layout.addWidget(heading)
            if line.command == "object" and len(line.tokens) > 3:
                resolved = model_name(self.document.stage.text, self.common_text(), line.tokens[3])
                if resolved:
                    hint = QLabel(f"Model {line.tokens[3]} = {resolved}")
                    hint.setObjectName("hint")
                    hint.setWordWrap(True)
                    layout.addWidget(hint)
            self.record_form(layout, [line])
        if object_line is None:
            layout.addWidget(QLabel("This object is defined in the common script (shared by all stages)."))

    def common_text(self) -> str:
        reader = getattr(self.document.provider, "common_script", None)
        return reader() if reader else ""

    def field_widget(self, field: Field, offset: int, decoded: list[Value], mixed: bool,
                     ids: set[str] | None = None) -> QWidget:
        value = decoded[0]
        ids = set(self.document.selection) if ids is None else set(ids)

        def commit(updated: Value) -> bool:
            try:
                self.document.set_field(ids, field, offset, updated)
                return True
            except ValueError as error:
                self.report_error(str(error))
                return False

        if field.kind == "enum":
            widget = QComboBox()
            widget.addItems(field.choices)
            widget.setPlaceholderText("Multiple values")
            widget.setCurrentIndex(-1 if mixed else widget.findText(str(value)))
            widget.textActivated.connect(commit)
            return widget
        if field.kind == "int":
            widget = QSpinBox()
            widget.setRange(-2147483648, 2147483647)
            widget.setValue(int(value))
            initial = widget.value()
            if mixed:
                widget.lineEdit().setText("—")
            widget.setKeyboardTracking(False)
            typed = typed_in(widget)
            widget.editingFinished.connect(
                lambda: commit(widget.value()) if widget.value() != initial or mixed and typed() else None)
            return widget
        if field.kind == "float":
            widget = self.decimal(float(value))
            initial = widget.value()
            if mixed:
                widget.lineEdit().setText("—")
            typed = typed_in(widget)
            widget.editingFinished.connect(
                lambda: commit(widget.value()) if widget.value() != initial or mixed and typed() else None)
            return widget
        if field.kind == "color":
            color = QColor.fromRgbF(*value)
            button = QPushButton("Multiple values" if mixed else color.name().upper())
            if not mixed:
                button.setStyleSheet(f"background: {color.name()}; color: {'black' if color.lightness() > 127 else 'white'};")

            def choose() -> None:
                picked = QColorDialog.getColor(color, self, field.name)
                if picked.isValid():
                    commit((picked.redF(), picked.greenF(), picked.blueF()))

            button.clicked.connect(choose)
            return button
        if field.kind == "vec3":
            container = QWidget()
            row = QHBoxLayout(container)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(3)
            for index, (axis, component) in enumerate(zip("XYZ", value)):
                control = self.decimal(component)
                control.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
                control.setPrefix(f"{axis} ")
                control.setToolTip(f"{field.name} {axis}")
                control.setMinimumWidth(48)
                row.addWidget(control)
                component_mixed = any(other[index] != component for other in decoded)
                if component_mixed:
                    control.lineEdit().setText(f"{axis} —")

                def update(spin=control, dim=index, initial=control.value(), mixed=component_mixed,
                           typed=typed_in(control)) -> None:
                    if spin.value() != initial or mixed and typed():
                        self.document.set_component(ids, field, offset, dim, spin.value())

                control.editingFinished.connect(update)
            return container
        widget = QLineEdit("" if mixed else str(value))
        widget.setPlaceholderText("Multiple values" if mixed else "")
        widget.setClearButtonEnabled(True)

        def update_text() -> None:
            if widget.isModified() and not commit(widget.text()):
                with QSignalBlocker(widget):
                    widget.setText("" if mixed else str(value))

        widget.editingFinished.connect(update_text)
        return widget

    def solid_toggle(self, keys: set, states: set) -> QPushButton:
        """The collision switch: a big coloured button at the top of Properties (one click flips it; a mixed
        selection becomes all solid). Applied to the level on Install (flags_after[1] bit 0, in-game test 11)."""
        state = "solid" if states == {True} else "ghost" if states == {False} else "mixed"
        text = {"solid": "■  SOLID\nBall and pins bump into it",
                "ghost": "□  NOT SOLID\nBall rolls straight through",
                "mixed": "◩  MIXED\nClick to make all solid"}[state]
        button = QPushButton(text)
        button.setObjectName("solidToggle")
        button.setProperty("state", state)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip("Collision. Click to switch whether the ball and pins bump into this or pass through "
                          "it (like the game's trees, shadows and water). Applied to the level on Install.")
        button.clicked.connect(lambda: self.document.set_solid(keys, state != "solid"))
        return button

    def node_panel(self, nodes: dict) -> None:
        """Transform editor for native .dat nodes (pose about each node's pivot)."""
        from ..model.native_nodes import NodeEdit

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 12, 10, 12)
        layout.setSpacing(12)
        self.replace_panel(panel)
        title = QLabel(next(iter(nodes.values())).label if len(nodes) == 1 else f"{len(nodes)} pieces selected")
        title.setObjectName("propertyTitle")
        layout.addWidget(title)
        kinds = {self.document.node_kind(key) for key in nodes} - {""}
        states = {self.document.is_solid(key) for key in nodes} - {None}
        if states and not kinds:
            layout.addWidget(self.solid_toggle(set(nodes), states))
        note = QLabel("Part of the lane. Your changes reach the game when you Install.")
        note.setWordWrap(True)
        layout.addWidget(note)
        if kinds:
            what = ("a light" if kinds == {"light"} else "an empty point" if len(nodes) == 1
                    else "lights or empty points")
            warning = QLabel(f"{'This is' if len(nodes) == 1 else 'The selection includes'} {what}: it has no "
                             "shape in the game. The orange cube is only an editor marker, so scaling it shows "
                             "nothing in-game. To build something, use Add (Box, Plane, Ramp, Cylinder) or a "
                             "prop from Prefabs.")
            warning.setWordWrap(True)
            warning.setObjectName("warning")
            layout.addWidget(warning)
        if any(item.label.casefold() == "real_ball" for item in nodes.values()):
            ball = QLabel("Ball start: where the ball starts each frame. Moving it also moves the end of the "
                          "lane's opening fly-through, so the camera finishes right behind the ball. The ball is a "
                          "physics object: from a raised start it drops onto whatever is below, so put a platform "
                          "(Add > Box) under it to start higher up (checked in-game).")
            ball.setWordWrap(True)
            ball.setObjectName("hint")
            layout.addWidget(ball)
        edits = {edit.path: edit for edit in self.document.project.node_edits}

        def pose(item):
            edit = edits.get(item.path)
            return edit or NodeEdit(item.path, item.pivot)

        form = QFormLayout()
        layout.addLayout(form)
        for attribute, label in (("position", "Position"), ("rotation", "Rotation"), ("scale", "Scale")):
            values = [getattr(pose(item), attribute) for item in nodes.values()]
            container = QWidget()
            row = QHBoxLayout(container)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(3)
            for axis in range(3):
                control = self.decimal(values[0][axis])
                control.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
                control.setPrefix(f"{'XYZ'[axis]} ")
                control.setMinimumWidth(48)
                varied = any(v[axis] != values[0][axis] for v in values)
                if varied:
                    control.lineEdit().setText(f"{'XYZ'[axis]} —")

                def update(spin=control, dim=axis, attr=attribute, initial=control.value(), varied=varied,
                           typed=typed_in(control)) -> None:
                    if spin.value() == initial and not (varied and typed()):
                        return
                    if attr == "scale" and spin.value() == 0:
                        self.report_error("Scale can't be 0: the piece would have no size.")
                        spin.setValue(initial)
                        return
                    changed = {}
                    for item in nodes.values():
                        current = pose(item)
                        vector = list(getattr(current, attr))
                        vector[dim] = spin.value()
                        changed[item.path] = NodeEdit(item.path, **{
                            "position": current.position, "rotation": current.rotation,
                            "scale": current.scale, attr: tuple(vector)})
                    self.document.set_node_edits(changed, f"Edit {attr} {'XYZ'[dim]}")

                control.editingFinished.connect(update)
                row.addWidget(control)
            form.addRow(label, container)
        removed = [key for key in nodes if self.document.is_removed(key)]
        if removed:
            gone = QLabel(f"{'This node is' if len(nodes) == 1 else f'{len(removed)} of these are'} removed from "
                          "the game (its name stays, so the stage's scripts still work).")
            gone.setWordWrap(True)
            gone.setObjectName("warning")
            layout.addWidget(gone)
            restore = QPushButton("Restore geometry")
            restore.clicked.connect(lambda: self.document.restore_geometry(removed))
            layout.addWidget(restore)
        buttons = QHBoxLayout()
        reset = QPushButton("Reset transform")
        reset.setToolTip("Put the selection back where the game had it")
        reset.clicked.connect(lambda: self.document.reset_transform(set(nodes)))
        buttons.addWidget(reset)
        drop = QPushButton("Drop to floor")
        drop.setToolTip("Lower the selection onto the surface below it (End)")
        drop.clicked.connect(lambda: self.window().drop_to_floor())
        buttons.addWidget(drop)
        layout.addLayout(buttons)
        if len(nodes) == 1:
            key = next(iter(nodes))
            expand = QPushButton("Expand into parts")
            expand.setToolTip("Edit this node's children separately (e.g. single pins). "
                              "Unavailable while the node itself is moved: reset it first.")
            expand.setEnabled(self.document.can_expand(key))
            expand.clicked.connect(lambda: self.document.expand_node(key))
            layout.addWidget(expand)
            if self.document.parent_path(key):
                collapse = QPushButton("Collapse to parent")
                collapse.setToolTip("Edit the parent as one piece again. Unavailable while a sibling part is moved.")
                collapse.setEnabled(self.document.can_collapse(key))
                collapse.clicked.connect(lambda: self.document.collapse_node(key))
                layout.addWidget(collapse)
        if len(nodes) == 1:
            key = next(iter(nodes))
            self.primitive_section(layout, key)
            if self.document.primitive_for(key) is None:  # shapes get their own picture instead (shared otherwise)
                self.texture_section(layout, key)
        layout.addStretch()

    def primitive_section(self, layout: QVBoxLayout, key: str) -> None:
        """Shape, size (world units) and material of an editor-made primitive."""
        entry = self.document.primitive_for(key)
        if entry is None:
            imported = self.document.import_for(key)
            if imported is not None:
                note = QLabel(f"Imported from {imported.source or 'a model file'}. Its materials are copies of "
                              "this lane's, showing the model's pictures and colours.")
                note.setWordWrap(True)
                note.setObjectName("hint")
                layout.addWidget(note)
                form = QFormLayout()
                glow = self.decimal(imported.glow)
                glow.setRange(0., 1.)
                glow.setSingleStep(.1)
                glow.setToolTip("Self-lighting: without it, faces turned away from the lane's lights are black.")
                glow.editingFinished.connect(
                    lambda spin=glow, k=key: self.document.set_import(k, glow=round(spin.value(), 3)))
                form.addRow("Self-lighting", glow)
                layout.addLayout(form)
            return
        from hbtools.build import PRIMITIVES
        heading = QLabel("Shape")
        heading.setObjectName("propertyTitle")
        layout.addWidget(heading)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        layout.addLayout(form)
        kind = QComboBox()
        kind.addItems(list(PRIMITIVES))
        kind.setCurrentText(entry.kind)
        kind.textActivated.connect(lambda text: self.document.set_primitive(key, kind=text))
        form.addRow("Kind", kind)
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        for axis in range(3):
            spin = self.decimal(entry.size[axis])
            spin.setRange(.01, 10000)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setPrefix(f"{'XYZ'[axis]} ")

            def resize(spin=spin, axis=axis, initial=spin.value()) -> None:
                if spin.value() != initial:
                    size = list(entry.size)
                    size[axis] = spin.value()
                    self.document.set_primitive(key, size=tuple(size))

            spin.editingFinished.connect(resize)
            box.addWidget(spin)
        form.addRow("Size (world units)", row)
        owned = getattr(self.document.provider, "owned_materials", lambda: {})()
        material = QComboBox()
        material.addItems(sorted(owned, key=str.casefold))
        current = entry.material or (next(iter(owned)) if owned else "")
        material.setCurrentText(current)
        material.textActivated.connect(lambda text: self.document.set_primitive(key, material=text))
        form.addRow("Material", material)

        picture_row = QWidget()
        buttons = QHBoxLayout(picture_row)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(3)
        choose = QPushButton("Choose Texture…" if entry.picture is None else "Change Texture…")
        choose.setToolTip("Pick a game texture or one of your pictures for only this shape (other shapes and "
                          "the lane keep theirs)")
        clear = QPushButton("Clear")
        clear.setEnabled(entry.picture is not None)

        def pick(_=False) -> None:
            from .texture_picker import TexturePicker
            picker = TexturePicker(self.window(), self.document, f"Texture for {entry.name}")
            if not picker.exec() or picker.choice is None:
                return
            if picker.choice[0] == "material":  # one of this lane's own: no private copy needed
                self.document.set_primitive(key, material=picker.choice[1], picture=None)
            else:
                self.document.set_primitive(key, picture=picker.choice[1])

        choose.clicked.connect(pick)
        clear.clicked.connect(lambda: self.document.set_primitive(key, picture=None))
        buttons.addWidget(choose, 1)
        buttons.addWidget(clear)
        form.addRow("Texture (this shape only)", picture_row)
        if entry.picture is not None:
            from PySide6.QtWidgets import QCheckBox
            stretch = QCheckBox("Stretch over each face (instead of repeating)")
            stretch.setChecked(entry.stretch)
            stretch.clicked.connect(lambda checked: self.document.set_primitive(key, stretch=bool(checked)))
            form.addRow("", stretch)

    def texture_section(self, layout: QVBoxLayout, key: str) -> None:
        """Thumbnails of this node's level-owned textures with Replace/Revert."""
        lister = getattr(self.document.provider, "node_materials", None)
        materials = lister(key) if lister else []
        if not materials:
            return
        from PySide6.QtGui import QImage, QPixmap
        from PySide6.QtWidgets import QFileDialog

        from ..model.native_textures import image_texture, preview

        heading = QLabel(f"Textures ({len(materials)})")
        heading.setObjectName("propertyTitle")
        layout.addWidget(heading)
        edits = {edit.material: edit for edit in self.document.project.texture_edits}
        for name, material in materials:
            edit = edits.get(name)
            try:
                pixels = preview(edit.png, material) if edit else image_texture(material).mipmaps()[0]
            except Exception:  # undecodable texture: still allow replacing it
                pixels = None
            row = QHBoxLayout()
            thumb = QLabel()
            thumb.setFixedSize(48, 48)
            if pixels is not None:
                rgba = np.ascontiguousarray(pixels)
                image = QImage(rgba.data, rgba.shape[1], rgba.shape[0], rgba.shape[1] * 4, QImage.Format.Format_RGBA8888)
                thumb.setPixmap(QPixmap.fromImage(image.copy()).scaled(48, 48))
            row.addWidget(thumb)
            texture = image_texture(material)
            label = QLabel(f"{name}{'  •' if edit else ''}\n{texture.width}×{texture.height}")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            details = QVBoxLayout()
            details.setSpacing(3)
            details.addWidget(label)
            buttons = QHBoxLayout()
            buttons.setSpacing(4)
            details.addLayout(buttons)
            row.addLayout(details, 1)
            replace_button = QPushButton("Replace…")

            def choose(_=False, material_name=name) -> None:
                path, _ = QFileDialog.getOpenFileName(self, f"Replace {material_name}", "",
                                                      "Images (*.png *.jpg *.jpeg *.bmp *.tga *.webp)")
                if not path:
                    return
                try:
                    from io import BytesIO

                    from PIL import Image
                    buffer = BytesIO()
                    Image.open(path).convert("RGBA").save(buffer, "PNG")
                    self.document.set_texture(material_name, buffer.getvalue(), f"Replace {material_name}")
                except Exception as error:  # report bad files instead of crashing the editor
                    self.report_error(f"Could not load {path}: {error}")

            replace_button.clicked.connect(choose)
            buttons.addWidget(replace_button)
            if edit:
                revert = QPushButton("Revert")
                revert.clicked.connect(lambda _=False, n=name: self.document.set_texture(n, None, f"Revert {n}"))
                buttons.addWidget(revert)
            buttons.addStretch()
            layout.addLayout(row)

    @staticmethod
    def decimal(value: float) -> QDoubleSpinBox:
        widget = DecimalInput()
        widget.setRange(-1e30, 1e30)
        widget.setDecimals(5)
        widget.setSingleStep(.1)
        widget.setKeyboardTracking(False)
        widget.setValue(value)
        return widget


def typed_in(spin: QAbstractSpinBox) -> Callable[[], bool]:
    """Whether someone typed in the box. With a mixed selection, typing the first item's own value still counts."""
    typed = []
    spin.lineEdit().textEdited.connect(typed.append)
    return lambda: bool(typed)


class DecimalInput(QDoubleSpinBox):
    def textFromValue(self, value: float) -> str:
        return self.locale().toString(value, "f", self.decimals()).rstrip("0").rstrip(
            self.locale().decimalPoint()
        )
