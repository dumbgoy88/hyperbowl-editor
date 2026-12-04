"""Single undo history shared by the script, inspector and viewport."""
from dataclasses import replace
from difflib import SequenceMatcher
from uuid import uuid4

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack

from ..model.backend import BACKENDS, Project
from ..model.demo import entity_line
from ..model.meshes import Vec3
from ..model.schema import Field, Value
from ..model.stage import Record, Stage


def normalized(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Change(QUndoCommand):
    def __init__(self, document: "Document", stage: Stage, label: str,
                 selected: set[str], merge: int) -> None:
        super().__init__(label)
        self.document = document
        self.before = document.stage
        self.after = stage
        self.before_selection = document.selection
        self.after_selection = selected
        self.merge = merge

    def id(self) -> int:
        return self.merge or -1

    def mergeWith(self, other: QUndoCommand) -> bool:
        if not isinstance(other, Change) or self.merge != other.merge:
            return False
        self.after, self.after_selection = other.after, other.after_selection
        return True

    def undo(self) -> None:
        self.document.apply(self.before, self.before_selection)

    def redo(self) -> None:
        self.document.apply(self.after, self.after_selection)


class Document(QObject):
    changed = Signal()
    reset = Signal()
    selection_changed = Signal()

    def __init__(self, project: Project, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.selection: set[str] = set()
        self.undo = QUndoStack(self)
        self.provider = self.backend.mesh_provider(project)

    @property
    def backend(self):
        return BACKENDS[self.project.backend]

    @property
    def stage(self) -> Stage:
        return self.project.stage

    def open(self, project: Project) -> None:
        provider = BACKENDS[project.backend].mesh_provider(project)
        self.project = project
        self.selection = set()
        self.provider = provider
        self.undo.clear()
        self.reset.emit()
        self.changed.emit()
        self.selection_changed.emit()

    def select(self, ids: set[str]) -> None:
        if self.selection != ids:
            self.selection = set(ids)
            self.selection_changed.emit()

    def apply(self, stage: Stage, selected: set[str]) -> None:
        self.project = replace(self.project, stage=stage)
        next_selection = selected & {record.id for record in stage.records}
        selection_changed = self.selection != next_selection
        self.selection = next_selection
        self.changed.emit()
        if selection_changed:
            self.selection_changed.emit()

    def change(self, stage: Stage, label: str, selected: set[str] | None = None,
               merge: int = 0) -> None:
        if stage != self.stage:
            self.undo.push(Change(self, stage, label, self.selection if selected is None else selected, merge))

    def script(self, text: str, merge: int = 0) -> None:
        if normalized(self.stage.text) == text:
            return
        if "\r\n" in self.stage.text:
            text = preserve_endings(self.stage.text, text)
        self.change(Stage.parse(text, self.stage.scene_index, self.stage), "Edit script", merge=merge)

    def set_field(self, ids: set[str], field: Field, offset: int, value: Value) -> None:
        edits = {record.id: record.with_value(field, offset, value)
                 for record in self.stage.records if record.id in ids}
        self.change(self.stage.update(edits), f"Edit {field.name}")

    def set_component(self, ids: set[str], field: Field, offset: int, axis: int, value: float) -> None:
        edits = {}
        for record in self.stage.records:
            if record.id not in ids:
                continue
            values = list(field.decode(record.tokens[1 + offset:1 + offset + field.width]))
            values[axis] = value
            edits[record.id] = record.with_value(field, offset, tuple(values))
        self.change(self.stage.update(edits), f"Edit {field.name} {'XYZ'[axis]}")

    def delete(self) -> None:
        self.change(self.stage.remove(self.selection), "Delete selection", set())

    def copy(self) -> str:
        return "".join(record.raw for record in self.stage.records if record.id in self.selection)

    def paste(self, text: str, label: str = "Paste commands") -> None:
        records = Stage.parse(text).records
        names = {r.label for r in self.stage.records if r.command in ("entity", "object")}
        rename = {}
        for record in records:
            if record.command not in ("entity", "object"):
                continue
            name = record.label
            candidate = name
            suffix = 2
            while candidate in names:
                candidate = f"{name}_{suffix}"
                suffix += 1
            names.add(candidate)
            if candidate != name:
                rename[name] = candidate
        added = []
        for record in records:
            if record.command in ("entity", "object", "placement", "physics") and record.label in rename:
                record = record.with_value(Field("Name"), 0, rename[record.label])
            added.append(record)
        self.change(self.stage.append(tuple(added)), label, {r.id for r in added})

    def place(self, model: str, position: Vec3) -> None:
        if self.project.backend != "demo" or model not in self.provider.names():
            return
        record = Record(uuid4().hex, entity_line(model, model, position))
        self.paste(record.raw, f"Place {model}")


def preserve_endings(before: str, after: str) -> str:
    original = before.split("\n")
    updated = after.split("\n")
    endings = {index: "\r" for index, line in enumerate(original[:-1]) if line.endswith("\r")}
    default = "\r" if len(endings) >= len(original) / 2 else ""
    old_lines = [line.removesuffix("\r") for line in original]
    matcher = SequenceMatcher(None, old_lines, updated, autojunk=False)
    for kind, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        for index in range(new_start, min(new_end, len(updated) - 1)):
            old = old_start + index - new_start
            ending = endings.get(old, "") if kind in ("equal", "replace") and old < old_end else default
            updated[index] += ending
    return "\n".join(updated)
