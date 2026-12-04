"""Scene tree and drag source for asset placement."""
from PySide6.QtCore import QMimeData, QSignalBlocker, Qt
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QTreeWidget, QTreeWidgetItem

from ..commands.document import Document
from ..model.backend import STAGE_NAMES
from ..model.schema import GROUPS
from ..viewport.widget import ASSET_MIME

ROLE = Qt.ItemDataRole.UserRole


class Outliner(QTreeWidget):
    def __init__(self, document: Document) -> None:
        super().__init__()
        self.document = document
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setIndentation(15)
        self.items: dict[str, QTreeWidgetItem] = {}
        self.groups: dict[tuple[int, str], QTreeWidgetItem] = {}
        self.itemSelectionChanged.connect(self.selection_from_tree)
        document.reset.connect(self.groups.clear)
        document.changed.connect(self.refresh)
        document.selection_changed.connect(self.selection_from_document)
        self.refresh()

    def refresh(self) -> None:
        scroll = self.verticalScrollBar().value()
        expanded = {key: item.isExpanded() for key, item in self.groups.items()}
        with QSignalBlocker(self):
            self.clear()
            self.groups.clear()
            self.items.clear()
            stage = self.document.stage
            by_scene = {}
            for record in stage.records:
                by_scene.setdefault(stage.scene_for(record), {}).setdefault(record.group, []).append(record)
            by_scene.setdefault(stage.scene_index, {})
            for index, groups in sorted(by_scene.items()):
                name = "Bowling Lane" if self.document.project.backend == "demo" else (
                    STAGE_NAMES[index - 1] if 1 <= index <= 6 else "Scene"
                )
                root = QTreeWidgetItem(self, [f"{index:02d}  {name}"])
                root.setFlags(root.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                root.setExpanded(True)
                for group in (*dict.fromkeys(GROUPS.values()), "Other commands"):
                    records = groups.get(group, [])
                    if not records and group in ("Placements", "Doors", "Physics", "Other commands"):
                        continue
                    parent = QTreeWidgetItem(root, [f"{group}  ({len(records)})"])
                    parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    self.groups[index, group] = parent
                    for record in records:
                        label = record.label
                        if record.command == "sound" and len(record.tokens) > 2:
                            label = record.tokens[2]
                        item = QTreeWidgetItem(parent, [label])
                        item.setData(0, ROLE, record.id)
                        item.setToolTip(0, record.raw.strip())
                        self.items[record.id] = item
                    parent.setExpanded(expanded.get((index, group), group == "Objects"))
                nodes = self.document.node_items() if index == stage.scene_index else {}
                if nodes:
                    group = "Level geometry"
                    edited = {edit.path for edit in self.document.project.node_edits}
                    parent = QTreeWidgetItem(root, [f"{group}  ({len(nodes)})"])
                    parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    self.groups[index, group] = parent
                    for key, node in nodes.items():
                        depth = node.path.count("/") - 1
                        text = "   " * depth + ("› " if depth else "") + node.label
                        item = QTreeWidgetItem(parent, [text + ("  •" if node.path in edited else "")])
                        item.setData(0, ROLE, key)
                        item.setToolTip(0, f"{node.root} / {node.label} (levelN.dat node)")
                        self.items[key] = item
                    parent.setExpanded(expanded.get((index, group), True))
            self.selection_from_document()
            self.verticalScrollBar().setValue(scroll)

    def selection_from_tree(self) -> None:
        self.document.select({item.data(0, ROLE) for item in self.selectedItems()})

    def selection_from_document(self) -> None:
        with QSignalBlocker(self):
            for record_id, item in self.items.items():
                selected = record_id in self.document.selection
                if selected:
                    item.parent().setExpanded(True)
                item.setSelected(selected)
            if len(self.document.selection) == 1:
                item = self.items.get(next(iter(self.document.selection)))
                if item:
                    self.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)


class Assets(QListWidget):
    def __init__(self, document: Document) -> None:
        super().__init__()
        self.document = document
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setUniformItemSizes(True)
        self.itemDoubleClicked.connect(lambda item: document.place(item.text(), (0., 0., 0.)))
        document.reset.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self.clear()
        # Digit names are the scoreboard numerals in common.dat; list real models first.
        names = sorted(self.document.provider.names(), key=lambda name: (name.isdigit(), name.casefold()))
        self.addItems(names)
        if self.document.project.backend == "native":
            tip = ("Models in this stage's level pack and common.dat. Placing new copies into a game stage "
                   "needs .dat stream support and is not available yet.")
            for row in range(self.count()):
                self.item(row).setToolTip(tip)
        can_place = self.document.project.backend == "demo"
        self.setDragEnabled(can_place)
        self.setToolTip("Drag a model into the viewport, or double-click to place it at the origin."
                        if can_place else "Native pack models referenced by the stage script.")

    def mimeTypes(self) -> list[str]:
        return [ASSET_MIME]

    def mimeData(self, items) -> QMimeData:
        data = QMimeData()
        if items:
            data.setData(ASSET_MIME, items[0].text().encode("utf-8"))
        return data
