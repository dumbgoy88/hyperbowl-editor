"""File > Import Model…: bring in a model from Blender, SketchUp, Maya, ... and place it in the stage.

The dialog reads the file once (`hbtools.importers.load_model`), then lets you pick the file's units and up
axis while a preview shows the model beside a real pin and ball from the game, with its size in game units
and metres. Accepting stores the model, already in game units, in the project (`NodeImport`).

File > Export Scale Reference… writes the game's ball and a rack of pins (`hbtools.reference`) as glTF or OBJ,
to load into the other editor and model at the right size (1 game unit is about 10 inches).
"""
from io import BytesIO
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QVBoxLayout,
)

from hbtools import importers
from hbtools.reference import scale_figures

PREVIEW = 360
BUSY_TRIANGLES = 5000  # Classic's whole level is ~2,400 polygons, Tokyo's ~15,600
FILTER = ("3D models (" + " ".join(f"*{ext}" for ext in importers.FORMATS) + ");;"
          + ";;".join(f"{name} (*{ext})" for ext, name in importers.FORMATS.items()) + ";;All files (*)")


def model_faces(model: importers.Model):
    """(points, normal, rgb, texture QImage | None, texels | None) per face, for thumbnails.render_faces."""
    from PIL import Image

    from ..model.thumbnails import _qimage
    pictures = []
    for material in model.materials:
        entry = (None, None)
        if material.image is not None:
            try:
                picture = Image.open(BytesIO(material.image)).convert("RGBA")
                picture.thumbnail((128, 128))
                pixels = np.asarray(picture, np.uint8).copy()
                pixels[..., :3] = np.clip(pixels[..., :3] * np.asarray(material.color[:3]), 0, 255)
                entry = (pixels, _qimage(pixels))
            except Exception:  # noqa: BLE001 - an unreadable picture only loses its texture in the preview
                pass
        pictures.append(entry)
    for face, uv, index in zip(model.faces, model.uvs, model.face_materials):
        points = model.positions[list(face)]
        normal = np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0)
        if not np.any(normal):
            continue
        material = model.materials[index] if index >= 0 else None
        rgb = np.clip(np.asarray(material.color[:3] if material else (.7, .7, .7), np.float64), 0, 1)
        pixels, qimage = pictures[index] if index >= 0 else (None, None)
        texels = None
        if pixels is not None and uv is not None:
            h, w = pixels.shape[:2]
            u, v = uv.mean(0)
            rgb = pixels[int((v % 1.) * h) % h, int((u % 1.) * w) % w, :3] / 255.
            texels = uv * (w, h)
        yield points, normal, rgb, (qimage if texels is not None else None), texels


def describe(size) -> str:
    w, h, d = (float(v) for v in size)
    metres = np.asarray(size) / importers.METRE
    return (f"{w:.2f} × {h:.2f} × {d:.2f} game units  (W × H × D)\n"
            f"≈ {metres[0]:.2f} × {metres[1]:.2f} × {metres[2]:.2f} m;  a pin is 1.5 tall, the ball 0.77")


class ImportDialog(QDialog):
    def __init__(self, model: importers.Model, filename: str, common=None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Import {filename}")
        self.model = model
        self.common = common
        self.settings = QSettings()
        self.reference = scale_figures(common)
        self.prepared: importers.Model | None = None
        self.preview = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedSize(PREVIEW, PREVIEW)
        self.preview.setStyleSheet("background: #1d2127; border-radius: 4px")
        self.name = QLineEdit("".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in Path(filename).stem)[:32])
        self.units = QComboBox()
        for label, factor in importers.UNITS.items():
            self.units.addItem(label.capitalize(), factor)
        self.units.addItem("Custom scale", None)
        remembered = self.settings.value("import/units", "game units")
        self.units.setCurrentIndex(max(0, self.units.findText(str(remembered).capitalize())))
        self.scale = QDoubleSpinBox(decimals=4, minimum=1e-4, maximum=1e5, singleStep=.1)
        self.scale.setValue(float(self.units.currentData() or 1.))
        self.up = QComboBox()
        self.up.addItem("Y up (glTF, Maya, Blender's exporters)", "Y")
        self.up.addItem("Z up (Blender scene, 3ds Max, SketchUp, CAD)", "Z")
        self.up.setCurrentIndex(1 if model.up == "Z" else 0)
        from ..model.native_nodes import GLOW
        self.glow = QDoubleSpinBox(decimals=2, minimum=0., maximum=1., singleStep=.1)
        self.glow.setValue(GLOW)
        self.glow.setToolTip("Lanes are lit from a few directions only: without some self-lighting, faces turned away "
                             "from the lights render black in-game. 0.4 is what the game's own props use.")
        self.flip = QCheckBox("Flip faces (the model looks black or inside out in-game)")
        self.flip.toggled.connect(self.schedule)
        self.size = QLabel()
        self.stats = QLabel(wordWrap=True)
        self.stats.setStyleSheet("color: #8b949e")
        self.units.currentIndexChanged.connect(self.unit_changed)
        self.scale.valueChanged.connect(self.schedule)
        self.up.currentIndexChanged.connect(self.schedule)
        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("File units", self.units)
        form.addRow("Scale", self.scale)
        form.addRow("Orientation", self.up)
        form.addRow("Self-lighting", self.glow)
        form.addRow(self.flip)
        form.addRow(self.size)
        form.addRow(self.stats)
        note = QLabel("Your model, with a pin and the ball from the game on its right. The model's base centre lands where the camera "
                      "looks; move, turn and size it afterwards like any other object. For new models, "
                      "File > Export Scale Reference gives you the ball and pins to model against.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8b949e")
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Import")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.preview)
        row.addLayout(form, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(buttons)
        self.timer = QTimer(self, singleShot=True, interval=120)
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    def unit_changed(self) -> None:
        factor = self.units.currentData()
        self.scale.setEnabled(factor is None)
        if factor is not None:
            self.scale.blockSignals(True)
            self.scale.setValue(float(factor))
            self.scale.blockSignals(False)
        self.schedule()

    def schedule(self) -> None:
        self.timer.start()

    def shaped(self) -> importers.Model:
        return importers.oriented(self.model, scale=self.scale.value(), up=self.up.currentData(),
                                  flip=self.flip.isChecked())

    def refresh(self) -> None:
        model = self.shaped()
        lo, hi = model.bounds()
        size = hi - lo
        self.size.setText(describe(size))
        textures = sum(m.image is not None for m in model.materials)
        count = len(model.materials)
        lines = [f"{model.triangles:,} triangles, {count} material{'s' if count != 1 else ''} "
                 f"({textures} with pictures)."]
        if model.triangles > BUSY_TRIANGLES:
            lines.append(f"That's a lot for a 2001 engine (Classic's whole lane is ~2,400 polygons): "
                         "consider simplifying it (Blender: Decimate).")
        if max(size) > 400:
            lines.append("Larger than a whole lane: are the file units right?")
        elif max(size) < .05:
            lines.append("Smaller than a fingertip: are the file units right?")
        lines += model.warnings[:6]
        self.stats.setText("\n".join(lines))
        self.preview.setPixmap(QPixmap.fromImage(self.render(model, size)))

    def render(self, model: importers.Model, size):
        from ..model.thumbnails import render_faces
        reference = self.reference
        shift = np.array([model.bounds()[1][0] + .6 - reference.bounds()[0][0], 0., 0.])  # pin + ball to the right
        moved = importers.Model(reference.positions + shift, reference.faces, reference.uvs,
                                reference.face_materials, reference.materials)
        polys = list(model_faces(model)) + list(model_faces(moved))
        return render_faces(polys, PREVIEW, (29, 33, 39, 255))  # back faces hidden, as in the game

    def accept(self) -> None:
        index = self.units.currentIndex()
        if self.units.currentData() is not None:
            self.settings.setValue("import/units", self.units.itemText(index).lower())
        self.prepared = importers.cleaned(self.shaped())
        super().accept()


def choose_and_load(parent) -> tuple[importers.Model, Path] | None:
    """Ask for a model file and read it (errors are shown). None when cancelled or unreadable."""
    from PySide6.QtWidgets import QMessageBox
    settings = QSettings()
    filename, _ = QFileDialog.getOpenFileName(parent, "Import 3D model", str(settings.value("import/folder", "")),
                                              FILTER)
    if not filename:
        return None
    path = Path(filename)
    settings.setValue("import/folder", str(path.parent))
    try:
        return importers.load_model(path), path
    except (importers.ModelError, OSError) as error:
        QMessageBox.warning(parent, "Can't import model", str(error))
        return None


def export_reference(parent, common=None) -> Path | None:
    """Ask where to save the scale reference (.glb or .obj) and write it. Returns the written path."""
    from PySide6.QtWidgets import QMessageBox

    from hbtools.reference import scale_reference
    settings = QSettings()
    start = Path(str(settings.value("import/folder", "") or Path.home())) / "hyperbowl_scale_reference.glb"
    filename, chosen = QFileDialog.getSaveFileName(parent, "Export scale reference (ball and pins)", str(start),
                                                   "glTF binary (*.glb);;Wavefront OBJ (*.obj)")
    if not filename:
        return None
    path = Path(filename)
    if path.suffix.casefold() not in (".glb", ".obj"):
        path = path.with_suffix(".obj" if "OBJ" in chosen else ".glb")
    try:
        model = scale_reference(common)
        if path.suffix.casefold() == ".obj":
            importers.write_obj(model, path)
        else:
            path.write_bytes(importers.write_glb(model))
    except OSError as error:
        QMessageBox.warning(parent, "Can't export", str(error))
        return None
    return path
