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
