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


def test_expand_move_single_pin_and_collapse_rules(document):
    rack_key, rack = pin_rack(document)
    assert document.can_expand(rack_key)
    document.expand_node(rack_key)
    items = document.node_items()
    assert rack_key not in items
    pins = {item.label: (key, item) for key, item in items.items() if item.path.startswith(rack.path + "/")}
    assert {f"p_pin_{n}" for n in range(1, 11)} <= set(pins)
    assert document.selection == {key for key, _ in pins.values()}, "expanding selects the parts"

    key, pin = pins["p_pin_10"]
    x, y, z = pin.pivot
    document.set_node_edits({pin.path: NodeEdit(pin.path, (x, y, z + 2))}, "Move pin")
    assert not document.can_collapse(key), "collapse is refused while a part is moved"

    files = BACKENDS["native"].export(document.project)
    from hbtools.dat import parse_dat, read_dat
    common = read_dat(document.project.data_dir / "common.dat")
    nodes = {n.name: n for n in parse_dat(files["level1.dat"], common=common).walk()}
    assert nodes["p_pin_10"].matrix[2, 3] == pytest.approx(2.0, abs=1e-4)   # was 0
    assert nodes["p_pin_1"].matrix[2, 3] == pytest.approx(-1.0, abs=0.05)   # untouched
    assert nodes["a_pin_1_10"].matrix[0, 3] == pytest.approx(0.0, abs=1e-4)  # rack untouched

    document.undo.undo()  # un-move
    assert document.can_collapse(key)
    document.collapse_node(key)
    assert rack_key in document.node_items()
    document.undo.undo()  # un-collapse
    document.undo.undo()  # un-expand
    assert document.project.expanded_nodes == ()


def test_project_file_keeps_expansion(document, tmp_path):
    rack_key, _ = pin_rack(document)
    document.expand_node(rack_key)
    path = tmp_path / "stage.hbproj"
    save_project(path, document.project, {})
    loaded, _ = load_project(path)
    assert loaded.expanded_nodes == document.project.expanded_nodes


def red_png():
    from io import BytesIO
    from PIL import Image
    buffer = BytesIO()
    Image.new("RGBA", (16, 16), (255, 0, 0, 255)).save(buffer, "PNG")
    return buffer.getvalue()


def test_texture_replace_export_undo_and_project_file(document, tmp_path):
    lane_key = next(k for k, v in document.node_items().items() if v.label == "lain")
    names = [name for name, _ in document.provider.node_materials(lane_key)]
    assert "a_wood_regalley_v1v1" in names
    seen = []
    document.textures_changed.connect(lambda: seen.append(1))
    document.set_texture("a_wood_regalley_v1v1", red_png(), "Replace")
    assert seen, "viewport is told to re-upload textures"
    files = BACKENDS["native"].export(document.project)
    from hbtools.dat import parse_dat, read_dat
    from hbeditor.model.native_textures import image_texture, level_materials
    pack = parse_dat(files["level1.dat"], common=read_dat(document.project.data_dir / "common.dat"))
    pixels = image_texture(level_materials(pack)["a_wood_regalley_v1v1"]).mipmaps()[0]
    assert pixels[..., 0].min() == 255 and pixels[..., 2].max() == 0

    path = tmp_path / "t.hbproj"
    save_project(path, document.project, {})
    assert load_project(path)[0].texture_edits == document.project.texture_edits

    document.undo.undo()
    assert document.project.texture_edits == ()
    assert "level1.dat" not in BACKENDS["native"].export(document.project)
    document.undo.redo()
    document.set_texture("a_wood_regalley_v1v1", None, "Revert")
    assert document.project.texture_edits == ()


def test_duplicate_move_delete_and_export(document, tmp_path):
    towers = next(k for k, v in document.node_items().items() if v.label == "towers_front")
    document.select({towers})
    document.duplicate_nodes()
    (copy_key,) = document.selection
    copy_item = document.node_items()[copy_key]
    assert copy_item.label == "towers_front_copy1"
    x, y, z = copy_item.pivot
    document.set_node_edits({copy_item.path: NodeEdit(copy_item.path, (x + 10.1, y, z - 17))}, "Move")

    files = BACKENDS["native"].export(document.project)
    from hbtools.dat import parse_dat, read_dat
    pack = parse_dat(files["level1.dat"], common=read_dat(document.project.data_dir / "common.dat"))
    copies = [n for n in pack.walk() if n.name == "towers_front_copy1"]
    assert len(copies) == 1 and copies[0].matrix[0, 3] == pytest.approx(10.1, abs=1e-3)

    path = tmp_path / "dup.hbproj"
    save_project(path, document.project, {})
    loaded, _ = load_project(path)
    assert loaded.node_copies == document.project.node_copies

    document.select({copy_key})
    document.duplicate_nodes()  # copy of the moved copy keeps its pose
    (second,) = document.selection
    assert next(i for i in document.instances() if i.id == second).position == pytest.approx((x + 10.1, y, z - 17))

    document.select({copy_key})
    assert document.delete_nodes()
    labels = [v.label for v in document.node_items().values()]
    assert "towers_front_copy1" not in labels and "towers_front_copy1_copy1" in labels
    moved = next(i for i in document.instances() if document.node_label(i.id) == "towers_front_copy1_copy1")
    assert moved.position == pytest.approx((x + 10.1, y, z - 17)), "edits follow the remapped path"

    towers_item = document.node_items()[towers]
    document.select({towers})
    assert document.delete_nodes() and towers in document.node_items(), "originals are never deleted"
    assert towers_item.label == "towers_front"
    assert document.project.removed_nodes == (towers_item.path,), "only their geometry is removed"
    for _ in range(5):
        document.undo.undo()
    assert document.project.node_copies == ()


def test_object_grouping_labels_and_reveal(document):
    from hbeditor.model.objects import model_name, related_records
    from hbeditor.model.schema import command_fields
    lines = related_records(document.stage, "Pin1")
    assert [r.command for r in lines][:3] == ["object", "placement", "physics"]
    common = document.provider.common_script()
    assert model_name(document.stage.text, common, "101") == "real_PIN (common)"
    labels = [f.name for f in command_fields("physics")]
    assert "Bounciness" in labels and "Rotational mass" in labels
    assert command_fields("object")[1].kind == "enum" and "CPin" in command_fields("object")[1].choices

    assert document.reveal_object("Pin1")
    (key,) = document.selection
    assert document.node_items()[key].label == "pin_1"
    assert any(p.endswith("/") is False for p in document.project.expanded_nodes)
    document.undo.undo()
    document.undo.undo()
    assert document.project.expanded_nodes == ()


def test_reopening_after_install_builds_from_originals(qtbot, data_dir, tmp_path):
    """Install & Play overwrites level1.dat; reopening that folder must not bake our edits in twice."""
    from hbeditor.io.install import install_files, restore_files
    from hbeditor.model import pristine
    backups = tmp_path / "backups"
    pristine.register(backups)
    try:
        document = Document(BACKENDS["native"].open_stage(data_dir, 1))
        towers = next(k for k, v in document.node_items().items() if v.label == "towers_front")
        document.select({towers})
        document.duplicate_nodes()
        backup = install_files(data_dir, BACKENDS["native"].export(document.project), backups)

        reopened = Document(BACKENDS["native"].open_stage(data_dir, 1))
        labels = [v.label for v in reopened.node_items().values()]
        assert "towers_front_copy1" not in labels, "the installed copy must not come back as original geometry"
        again = BACKENDS["native"].export(document.project)
        from hbtools.dat import parse_dat, read_dat
        pack = parse_dat(again["level1.dat"], common=read_dat(data_dir / "common.dat"))
        assert [n.name for n in pack.walk()].count("towers_front_copy1") == 1, "edits are not applied twice"

        restore_files(data_dir, backup)
        assert (data_dir / "level1.dat").read_bytes() == (DATA / "level1.dat").read_bytes()
    finally:
        pristine.BACKUP_ROOTS.remove(backups)


def test_primitives_add_resize_duplicate_delete_save_export(document, tmp_path):
    key = document.add_primitive("ramp", (0., .5, 0.), (2., 1., 4.), "a_clay_tone_v1v1")
    assert document.selection == {key}
    item = document.node_items()[key]
    assert item.label == "ramp1" and np.allclose(item.pivot, (0, .5, 0), atol=1e-4)
    document.set_primitive(key, size=(3., 1., 6.))
    assert document.primitive_for(key).size == (3., 1., 6.)
    document.select({key})
    document.duplicate_nodes()
    (copy_key,) = document.selection

    files = BACKENDS["native"].export(document.project)
    from hbtools.dat import parse_dat, read_dat
    pack = parse_dat(files["level1.dat"], common=read_dat(document.project.data_dir / "common.dat"))
    ramps = [n for n in pack.walk() if n.name.startswith("ramp1")]
    # a duplicated shape is a shape of its own (resizable, texture keeps tiling), with identical geometry
    assert len(ramps) == 2 and ramps[0].mesh is not ramps[1].mesh
    np.testing.assert_allclose(ramps[0].mesh.bounds, ramps[1].mesh.bounds)
    np.testing.assert_allclose(ramps[0].mesh.bounds, [[-1.5, -.5, -3], [1.5, .5, 3]], atol=1e-5)

    path = tmp_path / "p.hbproj"
    save_project(path, document.project, {})
    assert load_project(path)[0].node_copies == document.project.node_copies

    document.select({key})
    assert document.delete_nodes()
    labels = [v.label for v in document.node_items().values() if v.label.startswith("ramp1")]
    assert labels == ["ramp1_copy1"], "a duplicated shape is independent: deleting the original keeps it"
    document.undo.undo()
    assert sum(v.label.startswith("ramp1") for v in document.node_items().values()) == 2


def test_rotated_primitive_scale_preserves_bounds_and_tiles(document):
    from dataclasses import replace

    from hbtools.dat import parse_dat, read_dat
    from hbeditor.model.native_nodes import find, pose_matrix, subtree_bounds, world_matrix

    key = document.add_primitive("box", (5., 1., -9.))
    path = document.node_items()[key].path
    pose = NodeEdit(path, (7., 4., -2.), (20., 35., 10.))
    document.set_node_edits({path: pose}, "Move and rotate")
    before = document.project
    scaled = replace(pose, scale=(1., 5., 1.))

    def preview_bounds(edit):
        mesh, = document.provider.meshes(key)
        matrix = pose_matrix(edit.position, edit.rotation, edit.scale)
        points = mesh.positions @ matrix[:3, :3].T + matrix[:3, 3]
        return np.array([points.min(0), points.max(0)])

    expected = preview_bounds(scaled)
    document.set_node_edits({path: scaled}, "Scale")
    assert document.primitive_for(key).size == (2., 10., 2.)
    assert document.node_pose(key) == pose
    bounds = preview_bounds(document.node_pose(key))
    np.testing.assert_allclose(bounds.mean(0), pose.position)
    np.testing.assert_allclose(bounds, expected)
    mesh, = document.provider.meshes(key)
    assert mesh.uvs.max() == pytest.approx(5.)

    files = BACKENDS["native"].export(document.project)
    pack = parse_dat(files["level1.dat"], common=read_dat(document.project.data_dir / "common.dat"))
    node = find(pack, path)
    np.testing.assert_allclose(subtree_bounds(node, world_matrix(pack, path)), expected, atol=1e-5)
    assert node.mesh.uvs.max() == pytest.approx(5.)

    document.undo.undo()
    assert document.project == before
    assert document.primitive_for(key).size == (2., 2., 2.)
    np.testing.assert_allclose(preview_bounds(scaled), expected)
