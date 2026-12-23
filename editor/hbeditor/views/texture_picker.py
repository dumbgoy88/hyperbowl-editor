"""Texture picker: the game's own textures (this lane, the shared bowling set, every other lane) and the user's
picture folders (the install's Textures folder plus added folders), as a searchable thumbnail grid."""
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListView,
    QListWidget, QListWidgetItem, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from ..model.prefabs import STAGES, pack_for
from ..model.texture_library import IMAGE_SUFFIXES, SETTING, default_folder, folder_images, game_materials, material_png

THUMB = 88
ROLE = Qt.ItemDataRole.UserRole


def to_qimage(pixels: np.ndarray) -> QImage:
    rgba = np.ascontiguousarray(pixels[..., :4] if pixels.shape[2] >= 4 else
                                np.dstack([pixels, np.full(pixels.shape[:2], 255, np.uint8)]))
    h, w = rgba.shape[:2]
    return QImage(rgba.data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()


def square(image: QImage, size: int = THUMB) -> QImage:
    """The image fitted (aspect kept) and centred on a checkered square tile, so wide strips stay readable."""
    from PySide6.QtGui import QColor, QPainter
    tile = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    tile.fill(QColor("#2b3036"))
    painter = QPainter(tile)
    step = 8
    for y in range(0, size, step):
        for x in range((y // step) % 2 * step, size, 2 * step):
            painter.fillRect(x, y, step, step, QColor("#353b42"))
    fitted = image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if fitted.height() < size // 4:  # a very wide strip: repeat it down the tile so its pattern shows
        for y in range(0, size, fitted.height() or size):
            painter.drawImage(0, y, fitted)
    else:
        painter.drawImage((size - fitted.width()) // 2, (size - fitted.height()) // 2, fitted)
    painter.end()
    return tile


class TexturePicker(QDialog):
    """exec() then .choice: ("material", name) for one of this lane's own materials (no copy needed), or
    ("png", bytes, label) for anything else."""

    def __init__(self, parent, document, title: str = "Choose a texture", allow_lane_materials: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(900, 600)
        self.document = document
        self.allow_lane_materials = allow_lane_materials
        self.choice = None
        self.settings = QSettings()
        self.pending: list = []
        self.sources = QListWidget()
        self.sources.setMinimumWidth(200)
        add = QPushButton("Add Folder…")
        add.clicked.connect(self.add_folder)
        self.remove = QPushButton("Remove")
        self.remove.clicked.connect(self.remove_folder)
        self.open = QPushButton("Open Folder")
        self.open.clicked.connect(self.open_folder)
        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.sources, 1)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(self.remove)
        column.addLayout(row)
        column.addWidget(self.open)

        self.search = QLineEdit(placeholderText="Search textures…", clearButtonEnabled=True)
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 26, THUMB + 34))
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setWordWrap(True)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.info = QLabel()
        self.info.setStyleSheet("color: #8b949e")
        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.search)
        column.addWidget(self.grid, 1)
        column.addWidget(self.info)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(1, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        browse = buttons.addButton("Browse File…", QDialogButtonBox.ButtonRole.ActionRole)
        browse.clicked.connect(self.browse)
        buttons.accepted.connect(self.accept_current)
        buttons.rejected.connect(self.reject)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setEnabled(False)
        layout = QVBoxLayout(self)
        layout.addWidget(split, 1)
        layout.addWidget(buttons)

        self.timer = QTimer(self, interval=0)
        self.timer.timeout.connect(self.next_thumbnails)
        self.sources.currentItemChanged.connect(lambda *_: self.fill())
        self.search.textChanged.connect(self.filter)
        self.grid.currentItemChanged.connect(lambda *_: self.update_info())
        self.grid.itemDoubleClicked.connect(lambda *_: self.accept_current())
        self.fill_sources()

    # sources ---------------------------------------------------------------------------------
    @property
    def lane(self) -> int:
        return self.document.stage.scene_index

    def folders(self) -> list[Path]:
        stored = self.settings.value(SETTING, [], type=list) or []
        return [Path(p) for p in stored if p]

    def fill_sources(self) -> None:
        self.sources.clear()
        game = getattr(self.document.provider, "sources", None)
        if game is not None:
            order = [self.lane, 0, *(s for s in STAGES if s not in (0, self.lane))]
            for scene in order:
                label = ("This lane: " if scene == self.lane else "") + (
                    "Bowling (shared)" if scene == 0 else STAGES.get(scene, f"Scene {scene}"))
                item = QListWidgetItem(label, self.sources)
                item.setData(ROLE, ("lane", scene))
        mine = default_folder()
        try:
            mine.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        item = QListWidgetItem(f"My Textures  ({mine})", self.sources)
        item.setData(ROLE, ("folder", str(mine), False))
        for folder in self.folders():
            item = QListWidgetItem(f"{folder.name}  ({folder})", self.sources)
            item.setData(ROLE, ("folder", str(folder), True))
        self.sources.setCurrentRow(0)

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add a texture folder", str(default_folder()))
        if not folder:
            return
        folders = [str(p) for p in self.folders()]
        if folder not in folders:
            self.settings.setValue(SETTING, [*folders, folder])
        self.fill_sources()
        for row in range(self.sources.count()):
            data = self.sources.item(row).data(ROLE)
            if data[0] == "folder" and data[1] == folder:
                self.sources.setCurrentRow(row)

    def remove_folder(self) -> None:
        data = self.sources.currentItem().data(ROLE) if self.sources.currentItem() else None
        if not data or data[0] != "folder" or not data[2]:
            return
        self.settings.setValue(SETTING, [str(p) for p in self.folders() if str(p) != data[1]])
        self.fill_sources()

    def open_folder(self) -> None:
        data = self.sources.currentItem().data(ROLE) if self.sources.currentItem() else None
        folder = data[1] if data and data[0] == "folder" else str(default_folder())
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # grid ------------------------------------------------------------------------------------
    def fill(self) -> None:
        self.grid.clear()
        self.pending.clear()
        data = self.sources.currentItem().data(ROLE) if self.sources.currentItem() else None
        self.remove.setEnabled(bool(data and data[0] == "folder" and data[2]))
        self.open.setEnabled(bool(data and data[0] == "folder"))
        if data is None:
            return
        if data[0] == "lane":
            scene = data[1]
            try:
                pack = (self.document.provider.pack if scene == self.lane
                        else pack_for(self.document.provider.sources, scene))
                materials = game_materials(pack, scene)
            except (OSError, ValueError, KeyError) as error:
                self.info.setText(f"Couldn't read that lane's textures: {error}")
                return
            for name in sorted(materials, key=str.casefold):
                item = QListWidgetItem(name, self.grid)
                item.setData(ROLE, ("material", scene, name))
                item.setSizeHint(QSize(THUMB + 22, THUMB + 30))
                item.setToolTip(name)
                self.pending.append((item, materials[name]))
        else:
            for path in folder_images(Path(data[1])):
                item = QListWidgetItem(path.stem, self.grid)
                item.setData(ROLE, ("file", str(path)))
                item.setSizeHint(QSize(THUMB + 22, THUMB + 30))
                item.setToolTip(str(path))
                self.pending.append((item, path))
            if not self.grid.count():
                self.info.setText("No pictures here yet. Put PNG/JPG files in this folder (Open Folder), "
                                  "or Add Folder… to use another one.")
        self.filter(self.search.text())
        if self.pending:
            self.timer.start()

    def next_thumbnails(self) -> None:
        from ..model.native_textures import image_texture
        for _ in range(12):
            if not self.pending:
                self.timer.stop()
                return
            item, source = self.pending.pop(0)
            try:
                if isinstance(source, Path):
                    reader = QImageReader(str(source))
                    size = reader.size()
                    if size.isValid():
                        reader.setScaledSize(size.scaled(QSize(THUMB * 2, THUMB * 2),
                                                         Qt.AspectRatioMode.KeepAspectRatio))
                    image = reader.read()
                else:
                    levels = image_texture(source).mipmaps()
                    image = to_qimage(next((m for m in levels if max(m.shape[:2]) <= 128), levels[-1]))
                if not image.isNull():
                    item.setIcon(QIcon(QPixmap.fromImage(square(image))))
            except (RuntimeError, OSError, ValueError, IndexError):
                continue  # item gone, or an unreadable picture: it just has no thumbnail

    def filter(self, text: str) -> None:
        text = text.casefold().strip()
        for row in range(self.grid.count()):
            item = self.grid.item(row)
            item.setHidden(bool(text) and text not in item.text().casefold())

    def update_info(self) -> None:
        item = self.grid.currentItem()
        self.ok.setEnabled(item is not None)
        if item is None:
            return
        data = item.data(ROLE)
        self.info.setText(data[2] if data[0] == "material" else data[1])

    # result ----------------------------------------------------------------------------------
    def accept_current(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        data = item.data(ROLE)
        try:
            if data[0] == "material":
                _, scene, name = data
                if scene == self.lane and self.allow_lane_materials:
                    self.choice = ("material", name)
                else:
                    pack = (self.document.provider.pack if scene == self.lane
                            else pack_for(self.document.provider.sources, scene))
                    self.choice = ("png", material_png(game_materials(pack, scene)[name]), name)
            else:
                from .ball_skin import picture_png
                self.choice = ("png", picture_png(data[1]), Path(data[1]).stem)
        except (OSError, ValueError, KeyError) as error:
            self.info.setText(f"Couldn't use that texture: {error}")
            return
        self.accept()

    def browse(self) -> None:
        suffixes = " ".join(f"*{s}" for s in sorted(IMAGE_SUFFIXES))
        path, _ = QFileDialog.getOpenFileName(self, "Choose a picture", str(default_folder()),
                                              f"Images ({suffixes})")
        if not path:
            return
        from .ball_skin import picture_png
        try:
            self.choice = ("png", picture_png(path), Path(path).stem)
        except (OSError, ValueError) as error:
            self.info.setText(f"Couldn't read that picture: {error}")
            return
        self.accept()
