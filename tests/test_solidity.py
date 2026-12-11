"""Solid / not solid: flags_after[1] bit 0 gates a node's triangles in the collision octree."""
import os
from pathlib import Path
import shutil

import pytest

from hbeditor.commands.document import Document
from hbeditor.io.project import load_project, save_project
from hbeditor.model.backend import BACKENDS, export_level
from hbeditor.model.native_nodes import find, is_solid, own_solid

DATA = Path(os.environ.get("HB_DATA", ""))
pytestmark = pytest.mark.skipif(not (DATA / "level1.dat").is_file(), reason="set HB_DATA to the original disc Data")


@pytest.fixture()
def document(qtbot, tmp_path):
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "level6.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, target / name)
    return Document(BACKENDS["native"].open_stage(target, 1))


def reread(document):
    from hbtools import dat
    files = export_level(document.project)
    return dat.parse_dat(files["level1.dat"], common=dat.read_dat(document.project.data_dir / "common.dat"))


def key_of(document, label):
    return next(k for k, v in document.node_items().items() if v.label == label)


def test_original_flags_read_as_solid_or_not(document):
    assert document.is_solid(key_of(document, "towers_front")) is True
    document.expand_node(key_of(document, "tree_face"))  # sprite trees: shipped non-solid somewhere below
    pack = reread(document)
    assert is_solid(pack, "regalley_castle_v1v1/9")


def test_make_not_solid_then_solid_again_and_export(document, tmp_path):
    key = key_of(document, "towers_front")
    path = document.node_items()[key].path
    assert document.set_solid({key}, False) == 1
    assert document.is_solid(key) is False
    pack = reread(document)
    node = find(pack, path)
    assert not own_solid(node) and not is_solid(pack, path)
    assert all(own_solid(n) for n in list(node.walk())[1:])  # children keep their bits; the group prunes them
    saved = tmp_path / "s.hbproj"
    save_project(saved, document.project, {})
    assert load_project(saved)[0].solidity == ((path, False),)
    assert document.set_solid({key}, True) == 1 and document.is_solid(key) is True
    assert is_solid(reread(document), path)
    document.undo.undo()
    assert document.is_solid(key) is False


def test_a_prefab_can_be_made_not_solid_and_deleting_it_drops_the_setting(document):
    key = document.add_prefab(6, "tokyo/8/6", (0., 0., 15.), "Wall")
    path = document.node_items()[key].path
    document.set_solid({key}, False)
    assert not is_solid(reread(document), path)
    document.select({key})
    document.delete_nodes()
    assert document.project.solidity == ()


def test_duplicated_shapes_are_shapes_and_scaling_them_changes_size(document):
    from hbeditor.model.native_nodes import NodePrimitive
    key = document.add_primitive("box", (0., 1., 10.), (2., 2., 2.))
    document.select({key})
    document.duplicate_nodes()
    (copy,) = document.selection
    entry = document.project.node_copies[-1]
    assert isinstance(entry, NodePrimitive) and entry.name == document.node_items()[copy].label
    pose = document.node_pose(copy)
    document.set_node_edits({pose.path: pose.__class__(pose.path, pose.position, pose.rotation, (2., 10., 2.))}, "Scale")
    entry = next(c for c in document.project.node_copies if c.name == entry.name)
    assert entry.size == (4., 20., 4.) and document.node_pose(copy).scale == (1., 1., 1.)


def test_each_shape_can_have_its_own_picture(document, tmp_path):
    from io import BytesIO

    import numpy as np
    from PIL import Image

    from hbeditor.model.native_textures import image_texture
    out = BytesIO()
    Image.new("RGBA", (64, 64), (255, 0, 0, 255)).save(out, "PNG")
    red = out.getvalue()
    a = document.add_primitive("box", (0., 1., 10.), (2., 2., 2.))
    b = document.add_primitive("plane", (4., .05, 10.), (4., .1, 4.))
    document.set_primitive(a, picture=red, stretch=True)
    pack = reread(document)
    boxes = {n.name: n for n in pack.roots[0].children if n is not None}
    mat_a = boxes[document.node_items()[a].label].mesh.polygons[0].material
    mat_b = boxes[document.node_items()[b].label].mesh.polygons[0].material
    assert mat_a is not mat_b and mat_a.name.endswith("_picture")
    pixels = image_texture(mat_a).mipmaps()[0]
    assert (pixels[..., 0] > 250).all() and (pixels[..., 1] < 5).all()  # the picture
    assert not (image_texture(mat_b).mipmaps()[0][..., 1] < 5).all()   # the plane keeps the lane texture
    uvs = boxes[document.node_items()[a].label].mesh.uvs
    assert uvs.min() >= -1e-4 and uvs.max() <= 1 + 1e-4  # stretched: once per face
    saved = tmp_path / "p.hbproj"
    save_project(saved, document.project, {})
    entry = next(c for c in load_project(saved)[0].node_copies if c.name == document.node_items()[a].label)
    assert entry.picture == red and entry.stretch


def test_properties_collision_switch_is_prominent_and_flips(document):
    from PySide6.QtWidgets import QLabel, QPushButton
    from hbeditor.views.inspector import Inspector
    inspector = Inspector(document, lambda message: None)
    towers, lane = key_of(document, "towers_front"), key_of(document, "lain")

    def switch():
        panel = inspector.widget()
        button = panel.findChild(QPushButton, "solidToggle")
        title = panel.findChild(QLabel, "propertyTitle")
        widgets = [panel.layout().itemAt(i).widget() for i in range(panel.layout().count())]
        assert widgets.index(button) == widgets.index(title) + 1  # right under the title
        return button

    document.select({towers})
    assert switch().property("state") == "solid" and "SOLID" in switch().text()
    switch().click()
    assert document.is_solid(towers) is False and switch().property("state") == "ghost"
    document.select({towers, lane})
    assert switch().property("state") == "mixed"
    switch().click()  # a mixed selection becomes all solid
    assert document.is_solid(towers) is True and document.is_solid(lane) is True
