"""Texture picker: game textures from every lane plus the user's folders (needs HB_DATA for the game part)."""
import os
from pathlib import Path
import shutil

import pytest
from PIL import Image
from PySide6.QtCore import QSettings

from hbeditor.commands.document import Document
from hbeditor.model.backend import BACKENDS
from hbeditor.model.texture_library import SETTING, default_folder, folder_images

DATA = Path(os.environ.get("HB_DATA", ""))
pytestmark = pytest.mark.skipif(not (DATA / "level1.dat").is_file(), reason="set HB_DATA to the original disc Data")


@pytest.fixture()
def picker(qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("HB_GAME_ROOT", str(tmp_path / "game"))
    QSettings().setValue(SETTING, [])
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "level2.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, target / name)
    document = Document(BACKENDS["native"].open_stage(target, 1))
    from hbeditor.views.texture_picker import TexturePicker
    dialog = TexturePicker(None, document)
    qtbot.addWidget(dialog)
    yield dialog
    QSettings().setValue(SETTING, [])


def select(dialog, prefix):
    row = next(r for r in range(dialog.sources.count()) if dialog.sources.item(r).text().startswith(prefix))
    dialog.sources.setCurrentRow(row)


def test_lane_textures_folders_and_choices(picker, tmp_path):
    labels = [picker.sources.item(r).text() for r in range(picker.sources.count())]
    assert labels[0] == "This lane: Classic" and labels[1] == "Bowling (shared)" and "Rome" in labels
    assert default_folder().is_dir()  # the unified Textures folder is created in the install
    assert picker.grid.count() > 5
    picker.grid.setCurrentRow(0)
    picker.accept_current()
    assert picker.choice[0] == "material"  # this lane's own material: used directly

    select(picker, "Rome")
    picker.grid.setCurrentRow(0)
    picker.accept_current()
    assert picker.choice[0] == "png" and picker.choice[1][:4] == b"\x89PNG"  # another lane's: copied as a picture

    mine = tmp_path / "mine" / "sub"
    mine.mkdir(parents=True)
    Image.new("RGB", (8, 8), (0, 255, 0)).save(mine / "grass.jpg")
    assert folder_images(tmp_path / "mine") == [mine / "grass.jpg"]
    picker.settings.setValue(SETTING, [str(tmp_path / "mine")])
    picker.fill_sources()
    select(picker, "mine")
    assert picker.grid.count() == 1 and picker.remove.isEnabled()
    picker.search.setText("zzz")
    assert picker.grid.item(0).isHidden()
    picker.search.setText("")
    picker.grid.setCurrentRow(0)
    picker.accept_current()
    assert picker.choice[0] == "png" and picker.choice[2] == "grass"
    picker.remove_folder()
    assert picker.folders() == []
