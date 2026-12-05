"""Edit > Ball Skin…: pick a picture to wrap around the player's ball, with a live 3-angle preview."""
from io import BytesIO

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

from ..model.ball_skin import BallSkin, preview_ball

VIEW = 150
MAX_SIDE = 1024  # stored picture size cap (the ball texture itself is 256 x 256)
WRAPS = (("Twice around: the whole picture on each side", 2), ("Once around the ball", 1))


def picture_png(path: str) -> bytes:
    """Any common image file as PNG bytes, at most MAX_SIDE on its longer side."""
    from PIL import Image
    image = Image.open(path).convert("RGBA")
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def preview_strip(common, skin: BallSkin | None) -> QPixmap:
    """The (skinned) ball from three sides, as it would roll toward the pins."""
    from ..model.thumbnails import render
    ball = preview_ball(common, skin)
    strip = QImage(VIEW * 3, VIEW, QImage.Format.Format_ARGB32_Premultiplied)
    strip.fill(Qt.GlobalColor.transparent)
    painter = QPainter(strip)
    for index, yaw in enumerate((0., 120., 240.)):
        angle = np.radians(yaw)
        world = np.identity(4)
        world[:3, :3] = [[np.cos(angle), 0, np.sin(angle)], [0, 1, 0], [-np.sin(angle), 0, np.cos(angle)]]
        painter.drawImage(index * VIEW, 0, render(ball, world, VIEW))
    painter.end()
    return QPixmap.fromImage(strip)


class BallSkinDialog(QDialog):
    def __init__(self, parent, common, skin: BallSkin | None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ball Skin")
        self.common = common
        self.png = skin.png if skin else None
        self.removed = False
        self.preview = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(VIEW * 3, VIEW)
        choose = QPushButton("Choose Picture…")
        choose.clicked.connect(self.choose)
        self.wrap = QComboBox()
        for label, repeats in WRAPS:
            self.wrap.addItem(label, repeats)
        self.wrap.setCurrentIndex(next((i for i, (_, r) in enumerate(WRAPS) if skin and r == skin.repeats), 0))
        self.wrap.currentIndexChanged.connect(self.refresh)
        note = QLabel("The picture wraps around all six balls the game lets you pick, keeping its proportions "
                      "(its edges are extended to cover the rest of the ball). The balls are shared by every "
                      "lane, so once installed the skin shows on all of them; Restore puts the originals back.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8b949e")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.remove = buttons.addButton("Remove Skin", QDialogButtonBox.ButtonRole.DestructiveRole)
        self.remove.clicked.connect(self.remove_skin)
        self.remove.setEnabled(skin is not None)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(choose)
        row.addWidget(self.wrap, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(self.preview)
        layout.addLayout(row)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.refresh()

    def skin(self) -> BallSkin | None:
        return None if self.png is None else BallSkin(self.png, int(self.wrap.currentData()))

    def choose(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Picture for the ball", "",
                                                  "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tga)")
        if not filename:
            return
        try:
            self.png = picture_png(filename)
        except (OSError, ValueError) as error:
            self.preview.setText(f"Couldn't read that picture: {error}")
            return
        self.removed = False
        self.remove.setEnabled(True)
        self.refresh()

    def remove_skin(self) -> None:
        self.png = None
        self.removed = True
        self.remove.setEnabled(False)
        self.refresh()

    def refresh(self) -> None:
        self.wrap.setEnabled(self.png is not None)
        self.preview.setPixmap(preview_strip(self.common, self.skin()))
