"""Editing real level geometry through the editor's document (needs the original disc Data via HB_DATA)."""
import hashlib
import os
from pathlib import Path
import shutil

import numpy as np
import pytest

from hbeditor.commands.document import Document
from hbeditor.io.project import load_project, save_project
from hbeditor.model.backend import BACKENDS
from hbeditor.model.native_nodes import NodeEdit

DATA = Path(os.environ.get("HB_DATA", ""))
pytestmark = pytest.mark.skipif(not (DATA / "level1.dat").is_file(),
                                reason="set HB_DATA to the original disc Data directory")


@pytest.fixture()
def data_dir(tmp_path):
    """Copy only what Classic needs, so tests never touch the disc or the installed game."""
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, target / name)
    return target


@pytest.fixture()
def document(qtbot, data_dir):
    project = BACKENDS["native"].open_stage(data_dir, 1)
    return Document(project)


def pin_rack(document):
    return next((key, item) for key, item in document.node_items().items() if item.label == "a_pin_1_10")


def test_level_nodes_are_transformable_instances(document):
    items = {item.id: item for item in document.instances()}
    key, node = pin_rack(document)
    assert items[key].transformable
    assert items[key].position == node.pivot
    assert document.provider.meshes(key), "geometry-less nodes get a pickable marker"


def test_move_undo_export(document):
    key, node = pin_rack(document)
    x, y, z = node.pivot
    unedited = BACKENDS["native"].export(document.project)
    assert "level1.dat" not in unedited, "no node edits means the pack is not rewritten"

    document.set_node_edits({node.path: NodeEdit(node.path, (x + 1.5, y, z))}, "Move")
    moved = next(item for item in document.instances() if item.id == key)
    assert moved.position == (x + 1.5, y, z)

    files = BACKENDS["native"].export(document.project)
    from hbtools.dat import parse_dat, read_dat
    common = read_dat(document.project.data_dir / "common.dat")
    rack = next(n for n in parse_dat(files["level1.dat"], common=common).walk() if n.name == "a_pin_1_10")
    assert rack.matrix[0, 3] == pytest.approx(1.5, abs=1e-4)

    document.undo.undo()
    assert document.project.node_edits == ()
    document.undo.redo()
    assert len(document.project.node_edits) == 1


def test_project_file_keeps_node_edits(document, tmp_path):
    key, node = pin_rack(document)
    document.set_node_edits({node.path: NodeEdit(node.path, node.pivot, (0., 15., 0.), (1., 2., 1.))}, "Edit")
    path = tmp_path / "stage.hbproj"
    save_project(path, document.project, {})
    loaded, _ = load_project(path)
    assert loaded.node_edits == document.project.node_edits
    digest = lambda files: hashlib.sha256(files["level1.dat"]).hexdigest()  # noqa: E731
    assert digest(BACKENDS["native"].export(loaded)) == digest(BACKENDS["native"].export(document.project))
