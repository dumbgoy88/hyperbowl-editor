"""Prefabs dock: place props from any of the game's stages (and common.dat) into the open stage.

Two views share one search box:
- Catalog: curated props (data/prefabs.json) with thumbnails, filtered by stage.
- Browse game files: every node of every pack, as a lazily expanded tree.
Drag an entry into the viewport to drop it on the surface under the cursor, or double-click / Place to put it
where the camera is looking.
"""
import json

from PySide6.QtCore import QMimeData, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
    QPushButton, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..commands.document import Document
from ..model.prefabs import STAGES, children, load_catalog, pack_for, subtree_triangles

from ..viewport.widget import PREFAB_MIME
ROLE = Qt.ItemDataRole.UserRole
BROWSE = "Browse game files"
THUMB = 96


def mime_for(scene: int, path: str, label: str) -> QMimeData:
    data = QMimeData()
    data.setData(PREFAB_MIME, json.dumps({"scene": scene, "path": path, "label": label}).encode())
    return data


class CatalogList(QListWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(THUMB, THUMB))
        self.setGridSize(QSize(THUMB + 22, THUMB + 38))
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

    def mimeTypes(self) -> list[str]:
        return [PREFAB_MIME]

    def mimeData(self, items) -> QMimeData:
        scene, path, label = items[0].data(ROLE)
        return mime_for(scene, path, label)


class PackTree(QTreeWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setHeaderLabels(["Node", "Triangles"])
        self.setColumnWidth(0, 210)
        self.setUniformRowHeights(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)

    def mimeTypes(self) -> list[str]:
        return [PREFAB_MIME]

    def mimeData(self, items) -> QMimeData:
        data = items[0].data(0, ROLE)
        if not data or data[1] is None:
            return QMimeData()
        return mime_for(*data)


class PrefabPanel(QWidget):
    place_requested = Signal(int, str, str)  # scene, node path, label

    def __init__(self, document: Document) -> None:
        super().__init__()
        self.document = document
        self.catalog = load_catalog()
        self.icons: dict[tuple[int, str], QIcon] = {}
        self.pending: list = []
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search props…")
        self.search.setClearButtonEnabled(True)
        self.category = QComboBox()
        self.category.addItem("All stages")
        self.category.addItems(list(dict.fromkeys(p.category for p in self.catalog)))
        self.category.insertSeparator(self.category.count())
        self.category.addItem(BROWSE)
        self.list = CatalogList()
        self.tree = PackTree()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.list)
        self.stack.addWidget(self.tree)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.message)
        self.preview = QLabel()
        self.preview.setFixedSize(THUMB + 4, THUMB + 4)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.place = QPushButton("Place")
        self.place.setToolTip("Put the selected prop where the camera is looking (or drag it into the view)")
        self.place.clicked.connect(self.place_selected)

        top = QVBoxLayout()
        top.setSpacing(3)
        top.addWidget(self.search)
        top.addWidget(self.category)
        details = QHBoxLayout()
        details.addWidget(self.preview)
        side = QVBoxLayout()
        side.addWidget(self.info, 1)
        side.addWidget(self.place)
        details.addLayout(side, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(top)
        layout.addWidget(self.stack, 1)
        layout.addLayout(details)

        self.search.textChanged.connect(self.refresh)
        self.category.currentTextChanged.connect(self.refresh)
        self.list.currentItemChanged.connect(lambda *_: self.show_details())
        self.list.itemDoubleClicked.connect(lambda *_: self.place_selected())
        self.tree.currentItemChanged.connect(lambda *_: self.show_details())
        self.tree.itemDoubleClicked.connect(lambda *_: self.place_selected())
        self.tree.itemExpanded.connect(self.fill)
        self.timer = QTimer(self, interval=0)
        self.timer.timeout.connect(self.next_thumbnail)
        # Stop thumbnail work for the previous project before the deferred item rebuild.
        document.reset.connect(self.timer.stop)
        self.reset_timer = QTimer(self, singleShot=True, interval=0)
        self.reset_timer.timeout.connect(self.reset)
        document.reset.connect(self.reset_timer.start)
        self.reset()

    # data ------------------------------------------------------------------------------------
    @property
    def sources(self):
        return getattr(self.document.provider, "sources", None)

    def pack_file(self, scene: int):
        from ..model.native_scene import find_file
        directory = self.document.project.data_dir
        if directory is None:
            return None
        return find_file(directory, "common.dat" if scene == 0 else f"level{scene}.dat")

    def pack(self, scene: int):
        try:
            return pack_for(self.sources, scene)
        except (OSError, ValueError, KeyError):
            return None

    def icon(self, scene: int, path: str) -> QIcon | None:
        return self.icons.get((scene, path))

    def next_thumbnail(self) -> None:
        """Render one queued thumbnail per event-loop pass (cached on disk after the first time)."""
        from ..model.thumbnails import thumbnail
        while self.pending:
            item, scene, path = self.pending.pop(0)
            pack = self.pack(scene)
            if pack is None:
                continue
            try:
                image = thumbnail(pack, path, self.pack_file(scene), THUMB)
            except Exception as error:  # noqa: BLE001 - a bad node only loses its picture
                self.window().note(f"Thumbnail for {path}: {error}") if hasattr(self.window(), "note") else None
                continue
            icon = QIcon(QPixmap.fromImage(image))
            self.icons[scene, path] = icon
            try:
                item.setIcon(icon)
            except RuntimeError:  # the item was cleared meanwhile
                pass
            return
        self.timer.stop()

    # views -----------------------------------------------------------------------------------
    def reset(self) -> None:
        self.icons.clear()
        self.tree.clear()
        self.refresh()

    def refresh(self) -> None:
        self.pending.clear()
        if self.sources is None:
            self.message.setText("Start a map from a game lane (File › New Map from Lane…, Ctrl+Shift+N) to place props from all six lanes.")
            self.stack.setCurrentWidget(self.message)
            self.show_details()
            return
        if self.category.currentText() == BROWSE:
            self.stack.setCurrentWidget(self.tree)
            self.fill_tree()
        else:
            self.stack.setCurrentWidget(self.list)
            self.fill_list()
        self.show_details()

    def fill_list(self) -> None:
        self.list.clear()
        category = self.category.currentText()
        text = self.search.text()
        for prefab in self.catalog:
            if category != "All stages" and prefab.category != category or not prefab.matches(text):
                continue
            item = QListWidgetItem(prefab.label, self.list)
            item.setData(ROLE, (prefab.scene, prefab.path, prefab.label))
            item.setToolTip(f"{prefab.label}\nFrom {STAGES.get(prefab.scene, '?')}  ·  {prefab.tris} triangles"
                            f"\n{prefab.size[0]:.1f} × {prefab.size[1]:.1f} × {prefab.size[2]:.1f} units"
                            + ("\nAnimated in its own stage (placed as a still model)" if prefab.animated else ""))
            item.setSizeHint(QSize(THUMB + 20, THUMB + 36))
            if (icon := self.icon(prefab.scene, prefab.path)) is not None:
                item.setIcon(icon)
            else:
                self.pending.append((item, prefab.scene, prefab.path))
        if self.pending:
            self.timer.start()

    def fill_tree(self) -> None:
        self.tree.clear()
        text = self.search.text().casefold().strip()
        for scene, name in STAGES.items():
            top = QTreeWidgetItem(self.tree, [name if scene else "Bowling (common.dat)"])
            top.setData(0, ROLE, (scene, None, name))
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsDragEnabled)
            if text:
                pack = self.pack(scene)
                if pack is None:
                    continue
                matches = [(path, node) for path, node in self.walk(pack) if text in node.name.casefold()]
                for path, node in matches[:200]:
                    self.node_item(top, scene, path, node, lazy=False)
                top.setExpanded(bool(matches))
                top.setHidden(not matches)
            else:
                top.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

    @staticmethod
    def walk(pack):
        stack = [(root.name, root) for root in reversed(pack.roots)]
        while stack:
            path, node = stack.pop()
            yield path, node
            stack.extend((f"{path}/{i}", c) for i, c in reversed(list(enumerate(node.children))) if c is not None)

    def node_item(self, parent: QTreeWidgetItem, scene: int, path: str, node, lazy: bool = True) -> QTreeWidgetItem:
        tris = subtree_triangles(node)
        item = QTreeWidgetItem(parent, [node.name, str(tris) if tris else "—"])
        item.setData(0, ROLE, (scene, path, node.name))
        item.setToolTip(0, f"{node.name}\n{STAGES[scene]} · {path}")
        if lazy and any(c is not None for c in node.children):
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        return item

    def fill(self, item: QTreeWidgetItem) -> None:
        if item.childIndicatorPolicy() != QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator:
            return
        scene, path, _ = item.data(0, ROLE)
        pack = self.pack(scene)
        item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless)
        if pack is None:
            return
        for child_path, node in children(pack, path):
            self.node_item(item, scene, child_path, node)

    def selected(self):
        if self.stack.currentWidget() is self.list:
            item = self.list.currentItem()
            return item.data(ROLE) if item else None
        if self.stack.currentWidget() is self.tree:
            item = self.tree.currentItem()
            data = item.data(0, ROLE) if item else None
            return data if data and data[1] is not None else None
        return None

    def show_details(self) -> None:
        data = self.selected()
        self.place.setEnabled(data is not None)
        if data is None:
            self.preview.clear()
            self.info.setText("Drag a prop into the 3D view, or select one and press Place.")
            return
        scene, path, label = data
        icon = self.icon(scene, path)
        if icon is None:
            from ..model.thumbnails import thumbnail
            pack = self.pack(scene)
            if pack is not None:
                try:
                    icon = QIcon(QPixmap.fromImage(thumbnail(pack, path, self.pack_file(scene), THUMB)))
                    self.icons[scene, path] = icon
                except Exception:  # noqa: BLE001 - a bad node only loses its picture
                    icon = None
        self.preview.setPixmap(icon.pixmap(THUMB, THUMB) if icon else QPixmap())
        self.info.setText(f"<b>{label}</b><br>from {STAGES.get(scene, '?')}<br>"
                          f"<span style='color:#8b949e'>{path}</span>")

    def place_selected(self) -> None:
        if (data := self.selected()) is not None:
            self.place_requested.emit(*data)
