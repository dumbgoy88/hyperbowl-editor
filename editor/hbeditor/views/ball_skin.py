"""Edit > Ball Skin…: pick a picture to wrap around the player's ball, with a live 3-angle preview."""
from io import BytesIO

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout,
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


VIEWS = (("While aiming", 0.), ("Rolling", 90.), ("Other side", 180.))


def facing(degrees: float) -> np.ndarray:
    """World matrix that turns the ball's finger-hole side (+z) toward the preview camera (thumbnails.render looks
    from 35° yaw, 24° above), then spins it by `degrees`."""
    def yaw(value):
        a = np.radians(value)
        return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    world = np.identity(4)
    world[:3, :3] = yaw(35.) @ yaw(degrees)
    return world


def preview_strip(common, skin: BallSkin | None) -> QPixmap:
    """The starting ball (with its finger holes) as you see it while aiming, and from two more sides."""
    from ..model.thumbnails import render
    ball = preview_ball(common, skin)
    label = 18
    strip = QImage(VIEW * len(VIEWS), VIEW + label, QImage.Format.Format_ARGB32_Premultiplied)
    strip.fill(Qt.GlobalColor.transparent)
    painter = QPainter(strip)
    painter.setPen(Qt.GlobalColor.gray)
    for index, (name, degrees) in enumerate(VIEWS):
        painter.drawImage(index * VIEW, 0, render(ball, facing(degrees), VIEW))
        painter.drawText(index * VIEW, VIEW, VIEW, label, Qt.AlignmentFlag.AlignCenter, name)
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
        self.preview.setMinimumSize(VIEW * len(VIEWS), VIEW + 18)
        choose = QPushButton("Choose Picture…")
        choose.clicked.connect(self.choose)
        self.wrap = QComboBox()
        for label, repeats in WRAPS:
            self.wrap.addItem(label, repeats)
        self.wrap.setCurrentIndex(next((i for i, (_, r) in enumerate(WRAPS) if skin and r == skin.repeats), 0))
        self.wrap.currentIndexChanged.connect(self.refresh)
        self.turn = QSlider(Qt.Orientation.Horizontal)
        self.turn.setRange(-180, 180)
        self.turn.setSingleStep(5)
        self.turn.setPageStep(15)
        self.turn.setValue(round(skin.turn if skin else BallSkin.turn))
        self.turn_label = QLabel()
        self.turn.valueChanged.connect(self.refresh)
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
        turn_row = QHBoxLayout()
        turn_row.addWidget(QLabel("Turn"))
        turn_row.addWidget(self.turn, 1)
        turn_row.addWidget(self.turn_label)
        layout = QVBoxLayout(self)
        layout.addWidget(self.preview)
        layout.addLayout(row)
        layout.addLayout(turn_row)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.refresh()

    def skin(self) -> BallSkin | None:
        if self.png is None:
            return None
        return BallSkin(self.png, int(self.wrap.currentData()), float(self.turn.value()))

    def choose(self) -> None:
        document = getattr(self.parent(), "document", None)
        if document is not None and getattr(document.provider, "sources", None) is not None:
            from .texture_picker import TexturePicker
            picker = TexturePicker(self, document, "Picture for the ball", allow_lane_materials=False)
            if not picker.exec() or picker.choice is None:
                return
            self.png = picker.choice[1]
        else:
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
        self.turn.setEnabled(self.png is not None)
        value = self.turn.value()
        self.turn_label.setText("0° on the finger holes" if value == 0 else f"{value:+d}° from the finger holes")
        self.preview.setPixmap(preview_strip(self.common, self.skin()))
