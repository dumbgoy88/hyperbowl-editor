"""Scene tree and drag source for asset placement."""
from PySide6.QtCore import QMimeData, QPoint, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QLineEdit, QListWidget, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..commands.document import Document
from ..model.prefabs import STAGES
from ..model.schema import GROUPS
from ..viewport.widget import ASSET_MIME

ROLE = Qt.ItemDataRole.UserRole


class Outliner(QWidget):
    frame_requested = Signal()
    menu_requested = Signal(QPoint)  # global position

    def __init__(self, document: Document) -> None:
        super().__init__()
        self.document = document
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Find a piece… (Ctrl+F)")
        self.filter.setClearButtonEnabled(True)
        self.tree = QTreeWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.filter)
        layout.addWidget(self.tree)
        self.setFocusProxy(self.tree)
        shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.filter.setFocus)
        shortcut.activated.connect(self.filter.selectAll)
        self.filter.textChanged.connect(self.apply_filter)
        self.unfiltered_expansion = None
        self.roots: dict[int, QTreeWidgetItem] = {}
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setIndentation(15)
        self.items: dict[str, QTreeWidgetItem] = {}
        self.groups: dict[tuple[int, str], QTreeWidgetItem] = {}
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemDoubleClicked.connect(self.double_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.open_menu)
        self.tree.itemSelectionChanged.connect(self.selection_from_tree)
        document.reset.connect(self.reset_expansion)
        # A focus-out edit can change the document during a tree selection event.
        self.refresh_timer = QTimer(self, singleShot=True, interval=0)
        self.refresh_timer.timeout.connect(self.refresh)
        document.changed.connect(self.refresh_timer.start)
        document.selection_changed.connect(self.selection_from_document)
        self.refresh()

    def double_clicked(self, item: QTreeWidgetItem) -> None:
        if item.data(0, ROLE):
            self.frame_requested.emit()
        else:
            item.setExpanded(not item.isExpanded())

    def open_menu(self, position: QPoint) -> None:
        if (item := self.tree.itemAt(position)) and item.data(0, ROLE):
            self.menu_requested.emit(self.tree.viewport().mapToGlobal(position))

    def reset_expansion(self) -> None:
        self.groups.clear()
        self.unfiltered_expansion = None

    def apply_filter(self, text: str) -> None:
        query = text.casefold()
        branches = {**self.roots, **self.groups}
        if query and self.unfiltered_expansion is None:
            self.unfiltered_expansion = {key: item.isExpanded() for key, item in branches.items()}

        def visit(item: QTreeWidgetItem) -> bool:
            child_matches = False
            for index in range(item.childCount()):
                if visit(item.child(index)):
                    child_matches = True
            matches = child_matches or query in item.text(0).casefold()
            item.setHidden(not matches)
            if query and child_matches:
                item.setExpanded(True)
            return matches

        for root in self.roots.values():
            visit(root)
        if not query and self.unfiltered_expansion is not None:
            for key, expanded in self.unfiltered_expansion.items():
                if key in branches:
                    branches[key].setExpanded(expanded)
            self.unfiltered_expansion = None

    def refresh(self) -> None:
        scroll = self.tree.verticalScrollBar().value()
        expanded = {key: item.isExpanded() for key, item in self.groups.items()}
        with QSignalBlocker(self.tree):
            self.tree.clear()
            self.roots.clear()
            self.groups.clear()
            self.items.clear()
            stage = self.document.stage
            by_scene = {}
            for record in stage.records:
                by_scene.setdefault(stage.scene_for(record), {}).setdefault(record.group, []).append(record)
            by_scene.setdefault(stage.scene_index, {})
            for index, groups in sorted(by_scene.items()):
                name = "Bowling Lane" if self.document.project.backend == "demo" else (
                    STAGES[index] if 1 <= index <= 6 else "Shared by every lane")
                root = QTreeWidgetItem(self.tree, [name])
                self.roots[index] = root
                root.setFlags(root.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                root.setExpanded(True)
                nodes = self.document.node_items() if index == stage.scene_index else {}
                if nodes:
                    group = "Lane pieces"
                    edited = {edit.path for edit in self.document.project.node_edits}
                    parent = QTreeWidgetItem(root, [f"{group}  ({len(nodes)})"])
                    parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    self.groups[index, group] = parent
                    removed = set(self.document.project.removed_nodes)
                    for key, node in nodes.items():
                        depth = node.path.count("/") - 1
                        text = "   " * depth + ("› " if depth else "") + node.label
                        kind = self.document.node_kind(key)
                        text += f"  ({kind})" if kind else ""
                        ghost = not kind and self.document.is_solid(key) is False
                        if ghost:
                            text += "  ◌ not solid"
                        item = QTreeWidgetItem(parent, [text + ("  •" if node.path in edited else "")])
                        item.setData(0, ROLE, key)
                        item.setToolTip(0, f"{node.label}\nDouble-click to go to it, right-click for more")
                        if kind:
                            item.setForeground(0, QColor("#d29922"))
                            item.setToolTip(0, f"{node.label}: {'a light' if kind == 'light' else 'an empty point'}, "
                                               "invisible in the game. Its orange marker shows in the 3D view only "
                                               "when selected or with View > Show Empty Points.")
                        if ghost:  # same orange as the NOT SOLID switch in Properties
                            font = item.font(0)
                            font.setItalic(True)
                            item.setFont(0, font)
                            item.setForeground(0, QColor("#f0a070"))
                            item.setToolTip(0, f"{node.label}: not solid, so the ball rolls straight through it. "
                                               "Select it and click the switch at the top of Properties to change.")
                        if node.path in removed:
                            font = item.font(0)
                            font.setStrikeOut(True)
                            item.setFont(0, font)
                            item.setForeground(0, QColor("#7d8590"))
                            item.setToolTip(0, f"{node.label}: removed from the game. Select it and use "
                                               "Restore in Properties to bring it back.")
                        self.items[key] = item
                    parent.setExpanded(expanded.get((index, group), True))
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
                    parent.setExpanded(expanded.get((index, group), group == "Objects" and self.document.project.backend == "demo"))
            self.selection_from_document()
            self.apply_filter(self.filter.text())
            self.tree.verticalScrollBar().setValue(scroll)

    def selection_from_tree(self) -> None:
        self.document.select({item.data(0, ROLE) for item in self.tree.selectedItems()})

    def selection_from_document(self) -> None:
        with QSignalBlocker(self.tree):
            for record_id, item in self.items.items():
                selected = record_id in self.document.selection
                if selected:
                    item.parent().setExpanded(True)
                item.setSelected(selected)
            if len(self.document.selection) == 1:
                item = self.items.get(next(iter(self.document.selection)))
                if item and not item.isHidden():
                    self.tree.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)


class Assets(QListWidget):
    def __init__(self, document: Document) -> None:
        super().__init__()
        self.document = document
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setUniformItemSizes(True)
        self.itemDoubleClicked.connect(lambda item: document.place(item.text(), (0., 0., 0.)))
        self.refresh_timer = QTimer(self, singleShot=True, interval=0)
        self.refresh_timer.timeout.connect(self.refresh)
        document.reset.connect(self.refresh_timer.start)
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
