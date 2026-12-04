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

    def refresh(self) -> None:
        selected = [record for record in self.document.stage.records if record.id in self.document.selection]
        nodes = {key: item for key, item in self.document.node_items().items() if key in self.document.selection}
        if nodes and not selected:
            signature = ("nodes", tuple(sorted(nodes)), self.document.project.node_edits,
                         self.document.project.expanded_nodes, self.document.project.texture_edits)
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
        self.setWidget(panel)
        if not selected:
            layout.addWidget(QLabel("Select an item to inspect its properties."))
            layout.addStretch()
            return
        title = QLabel(selected[0].label if len(selected) == 1 else f"{len(selected)} items selected")
        title.setObjectName("propertyTitle")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        layout.addWidget(title)
        commands = {record.command for record in selected}
        if len(commands) == 1:
            form = QFormLayout()
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            form.setVerticalSpacing(7)
            layout.addLayout(form)
            parameters = [record.parameters() for record in selected]
            for column in zip(*parameters):
                field, offset, _ = column[0]
                if any(other != field or index != offset for other, index, _ in column):
                    continue
                try:
                    decoded = [field.decode(tokens) for _, _, tokens in column]
                except ValueError:
                    continue
                mixed = any(value != decoded[0] for value in decoded)
                widget = self.field_widget(field, offset, decoded, mixed)
                if mixed:
                    widget.setToolTip("Multiple values. Editing applies the value to the selection.")
                form.addRow(field.name, widget)
        else:
            layout.addWidget(QLabel("Select commands of the same type to edit them together."))
        layout.addStretch()

    def field_widget(self, field: Field, offset: int, decoded: list[Value], mixed: bool) -> QWidget:
        value = decoded[0]
        ids = set(self.document.selection)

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
            widget.editingFinished.connect(lambda: commit(widget.value()) if widget.value() != initial else None)
            return widget
        if field.kind == "float":
            widget = self.decimal(float(value))
            initial = widget.value()
            if mixed:
                widget.lineEdit().setText("—")
            widget.editingFinished.connect(lambda: commit(widget.value()) if widget.value() != initial else None)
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

                def update(spin=control, dim=index, initial=control.value()) -> None:
                    if spin.value() != initial:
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

    def node_panel(self, nodes: dict) -> None:
        """Transform editor for native .dat nodes (pose about each node's pivot)."""
        from ..model.native_nodes import NodeEdit

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 12, 10, 12)
        layout.setSpacing(12)
        self.setWidget(panel)
        title = QLabel(next(iter(nodes.values())).label if len(nodes) == 1 else f"{len(nodes)} nodes selected")
        title.setObjectName("propertyTitle")
        layout.addWidget(title)
        note = QLabel("Level geometry node (levelN.dat). Transforms are applied to the pack on Install.")
        note.setWordWrap(True)
        layout.addWidget(note)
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
                if any(v[axis] != values[0][axis] for v in values):
                    control.lineEdit().setText(f"{'XYZ'[axis]} —")

                def update(spin=control, dim=axis, attr=attribute, initial=control.value()) -> None:
                    if spin.value() == initial:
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
        reset = QPushButton("Reset transform")
        reset.clicked.connect(lambda: self.document.set_node_edits(
            {item.path: NodeEdit(item.path, item.pivot) for item in nodes.values()}, "Reset transform"))
        layout.addWidget(reset)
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
            self.texture_section(layout, next(iter(nodes)))
        layout.addStretch()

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


class DecimalInput(QDoubleSpinBox):
    def textFromValue(self, value: float) -> str:
        return self.locale().toString(value, "f", self.decimals()).rstrip("0").rstrip(
            self.locale().decimalPoint()
        )
