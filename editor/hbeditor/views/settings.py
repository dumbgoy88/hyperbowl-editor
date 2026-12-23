"""Stage Settings dock: friendly gameplay tuning on top of the stage script (undoable like any edit)."""
from math import isfinite

from PySide6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from ..commands.document import Document
from .inspector import DecimalInput
from ..model.settings import PHYSICS, clear_setting, physics, read_settings, set_physics, set_setting


def number(text: str | None) -> float:
    """A script number, or 0 while it is being typed or misspelt (Problems reports it)."""
    try:
        value = float((text or "0").rstrip("fF"))
    except ValueError:
        return 0.
    return value if isfinite(value) else 0.


class SettingsPanel(QScrollArea):
    def __init__(self, document: Document) -> None:
        super().__init__()
        self.document = document
        self.setWidgetResizable(True)
        self.signature = None
        document.changed.connect(self.refresh)
        document.reset.connect(self.refresh)
        self.refresh()

    def common_text(self) -> str:
        reader = getattr(self.document.provider, "common_script", None)
        return reader() if reader else ""

    def refresh(self) -> None:
        stage = self.document.stage
        signature = (self.document.project.backend, stage.scene_index, stage.text)
        if signature == self.signature:
            return
        self.signature = signature
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 12, 10, 12)
        layout.setSpacing(10)
        old = self.takeWidget()  # deleted later: an edit committed from one of its inputs rebuilds this panel
        self.setWidget(panel)
        if old is not None:
            old.hide()
            old.deleteLater()
        if self.document.project.backend != "native":
            layout.addWidget(QLabel("Open a game stage to edit its settings."))
            layout.addStretch()
            return

        title = QLabel("Gameplay")
        title.setObjectName("propertyTitle")
        layout.addWidget(title)
        form = self.form()
        layout.addLayout(form)
        for entry in read_settings(stage, self.common_text()):
            form.addRow(self.label(entry), self.editor(entry))

        title = QLabel("Physics")
        title.setObjectName("propertyTitle")
        layout.addWidget(title)
        form = self.form()
        layout.addLayout(form)
        _, values = physics(stage)
        values = values or ("20", ".2", ".8")
        for axis, ((_, label), text) in enumerate(zip(PHYSICS, values)):
            spin = self.decimal(number(text))

            def commit(spin=spin, axis=axis, initial=spin.value()) -> None:
                if spin.value() != initial:
                    self.document.change(set_physics(self.document.stage, axis, spin.value()),
                                         f"Set {PHYSICS[axis][1].lower()}")

            spin.editingFinished.connect(commit)
            form.addRow(label, spin)
        note = QLabel("* Our best guess from the name; not checked in the game yet.")
        note.setWordWrap(True)
        note.setObjectName("hint")
        layout.addWidget(note)
        layout.addStretch()

    @staticmethod
    def form() -> QFormLayout:
        # label above field: the dock is narrow and labels like "Camera turns with the ball" are long
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(4)
        return form

    def label(self, entry) -> QLabel:
        setting = entry.setting
        text = setting.label + ("" if setting.verified else " *")
        label = QLabel(text)
        label.setToolTip(f"{setting.help}\nScript name: {setting.name}")
        return label

    def editor(self, entry) -> QWidget:
        setting = entry.setting
        current = entry.value if entry.value is not None else entry.inherited
        value = number(current)
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)

        def commit(value: float) -> None:
            self.document.change(set_setting(self.document.stage, setting.name, value), f"Set {setting.label}")

        if setting.kind == "bool":
            widget = QCheckBox()
            widget.setChecked(bool(value) != setting.inverted)
            widget.toggled.connect(lambda on: commit(int(on != setting.inverted)))
        elif setting.kind == "int":
            widget = QSpinBox()
            widget.setRange(int(setting.minimum), int(setting.maximum))
            widget.setValue(int(max(setting.minimum, min(value, setting.maximum))))
            widget.setSuffix(f" {setting.unit}" if setting.unit else "")
            widget.setKeyboardTracking(False)
            widget.editingFinished.connect(
                lambda w=widget, initial=widget.value(): commit(w.value()) if w.value() != initial else None)
        else:
            widget = self.decimal(value)
            widget.setRange(setting.minimum, setting.maximum)
            widget.setSuffix(f" {setting.unit}" if setting.unit else "")
            widget.editingFinished.connect(
                lambda w=widget, initial=widget.value(): commit(w.value()) if w.value() != initial else None)
        box.addWidget(widget, 1)
        if entry.value is None:
            state = QLabel("default" if entry.inherited is not None else "not set")
            state.setToolTip("The game's shared value. Changing it sets it for this lane only.")
            state.setObjectName("hint")
            box.addWidget(state)
        else:
            reset = QPushButton("↺")
            reset.setFixedWidth(28)
            reset.setToolTip(f"Go back to the game's shared value ({entry.inherited or 'none'})")
            reset.clicked.connect(lambda: self.document.change(
                clear_setting(self.document.stage, setting.name), f"Reset {setting.label}"))
            box.addWidget(reset)
        return row

    @staticmethod
    def decimal(value: float) -> QDoubleSpinBox:
        widget = DecimalInput()
        widget.setRange(-1e6, 1e6)
        widget.setDecimals(4)
        widget.setSingleStep(.1)
        widget.setKeyboardTracking(False)
        widget.setValue(value)
        return widget
