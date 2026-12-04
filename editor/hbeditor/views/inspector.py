"""Typed, schema-driven Properties dock."""
from collections.abc import Callable

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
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
                widget = self.field_widget(field, offset, decoded[0], mixed)
                if mixed:
                    widget.setToolTip("Multiple values. Editing applies the value to the selection.")
                form.addRow(field.name, widget)
        else:
            layout.addWidget(QLabel("Select commands of the same type to edit them together."))
        layout.addStretch()

    def field_widget(self, field: Field, offset: int, value: Value, mixed: bool) -> QWidget:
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
            controls = []
            for axis, component in zip("XYZ", value):
                control = self.decimal(component)
                control.setPrefix(f"{axis} ")
                control.setToolTip(axis)
                control.setMinimumWidth(43)
                row.addWidget(control)
                controls.append(control)
                if mixed:
                    control.lineEdit().setText(f"{axis} —")
            initial = tuple(control.value() for control in controls)

            def update() -> None:
                values = tuple(control.value() for control in controls)
                if values != initial:
                    commit(values)

            for control in controls:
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

    @staticmethod
    def decimal(value: float) -> QDoubleSpinBox:
        widget = QDoubleSpinBox()
        widget.setRange(-1e30, 1e30)
        widget.setDecimals(5)
        widget.setSingleStep(.1)
        widget.setKeyboardTracking(False)
        widget.setValue(value)
        return widget
