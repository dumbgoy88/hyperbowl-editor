"""Native .dat node editing (pure logic, no Qt). Needs the original disc Data via HB_DATA."""
import hashlib
import os
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "editor")]
from hbtools.dat import parse_dat, read_dat  # noqa: E402
from hbeditor.model.native_nodes import NodeEdit, apply_edits, editable_nodes  # noqa: E402

DATA = Path(os.environ.get("HB_DATA", ""))
pytestmark = pytest.mark.skipif(not (DATA / "level1.dat").is_file(),
                                reason="set HB_DATA to the original disc Data directory")
ROOTS = ["RegAlley_Castle_v1v1"]


@pytest.fixture()
def pack():
    return read_dat(DATA / "level1.dat")


def by_label(nodes, label):
    return next(entry for entry in nodes.values() if entry[0].label == label)


def test_editable_nodes_found(pack):
    labels = {entry[0].label for entry in editable_nodes(pack, ROOTS).values()}
    assert {"a_pin_1_10", "towers_front", "lain"} <= labels


def test_default_pose_is_byte_identical(pack):
    original = pack.to_bytes()
    edits = [NodeEdit(item.path, item.pivot) for item, _, _ in editable_nodes(pack, ROOTS).values()]
    assert apply_edits(pack, ROOTS, edits) == 0
    # compare digests: a failing == on 2.5 MB bytes makes pytest build a huge diff (OOM)
    assert hashlib.sha256(pack.to_bytes()).hexdigest() == hashlib.sha256(original).hexdigest()


def test_translation_matches_in_game_test_2(pack):
    item, node, _ = by_label(editable_nodes(pack, ROOTS), "towers_front")
    before = np.array(node.matrix)
    x, y, z = item.pivot
    assert apply_edits(pack, ROOTS, [NodeEdit(item.path, (x, y + 6, z))]) == 1
    expected = before.copy()
    expected[1, 3] += 6
    np.testing.assert_allclose(node.matrix, expected, atol=1e-4)
    common = read_dat(DATA / "common.dat")
    reparsed = parse_dat(pack.to_bytes(), common=common)
    moved = next(n for n in reparsed.walk() if n.name == "towers_front")
    np.testing.assert_allclose(moved.matrix, expected, atol=1e-4)


def test_rotation_about_pivot_keeps_pivot_fixed(pack):
    nodes = editable_nodes(pack, ROOTS)
    item, _, _ = by_label(nodes, "a_pin_1_10")
    apply_edits(pack, ROOTS, [NodeEdit(item.path, item.pivot, (0., 90., 0.))])
    moved_item, _, _ = by_label(editable_nodes(pack, ROOTS), "a_pin_1_10")
    np.testing.assert_allclose(moved_item.pivot, item.pivot, atol=1e-3)


def test_placed_models_resolves_placement_object_load_chain():
    from hbeditor.model.native_mesh import placed_models
    common = "object Pin1 CPin 101 102 108 2 1 0 1 1 3 0 2\nload real_PIN 101 -1 1 none -1 0 ; comment\n"
    stage = "placement Pin1 1 -1 PIN_1 0 0\nplacement Ghost 1 -1 NOWHERE 0 0\n"
    assert placed_models(stage, common) == {"pin_1": "real_pin"}


def test_texture_edit_round_trips_through_the_pack(pack):
    from io import BytesIO
    from PIL import Image
    from hbeditor.model.native_textures import (TextureEdit, apply_texture_edits, image_texture,
                                                level_materials, materials_in)
    owned = level_materials(pack)
    assert "a_wood_regalley_v1v1" in owned
    assert "real_pin" not in {m.lower() for m in owned}, "common.dat materials are not level-editable"
    lane = next(n for n in pack.walk() if n.name == "lain")
    assert "a_wood_regalley_v1v1" in materials_in(lane)
    png = BytesIO()
    Image.new("RGBA", (64, 32), (255, 0, 0, 255)).save(png, "PNG")
    before = image_texture(owned["a_wood_regalley_v1v1"])
    size, mips = (before.width, before.height), len(before.mipmaps())
    assert apply_texture_edits(pack, [TextureEdit("a_wood_regalley_v1v1", png.getvalue())]) == 1
    reparsed = parse_dat(pack.to_bytes(), common=read_dat(DATA / "common.dat"))
    after = image_texture(level_materials(reparsed)["a_wood_regalley_v1v1"])
    levels = after.mipmaps()
    assert (after.width, after.height) == size and len(levels) == mips
    assert levels[0][..., 0].min() == 255 and levels[0][..., 1].max() == 0


def test_copies_append_share_meshes_and_round_trip(pack):
    from hbeditor.model.native_nodes import NodeCopy, apply_copies, remove_copies, remap_after_delete
    nodes = editable_nodes(pack, ROOTS)
    item, source, _ = by_label(nodes, "towers_front")
    original = hashlib.sha256(pack.to_bytes()).hexdigest()
    added = apply_copies(pack, [NodeCopy(item.path, "towers_front_copy1")])
    (_, twin, path), = added
    copy_item, copy_node, _ = editable_nodes(pack, ROOTS)[path]
    assert copy_item.label == "towers_front_copy1" and copy_item.pivot == item.pivot
    meshes = lambda n: [x.mesh for x in n.walk() if x.mesh is not None]  # noqa: E731
    assert all(a is b for a, b in zip(meshes(copy_node), meshes(source))), "meshes are shared, not duplicated"
    apply_edits(pack, ROOTS, [NodeEdit(path, (item.pivot[0] + 10, *item.pivot[1:]))])
    reparsed = parse_dat(pack.to_bytes(), common=read_dat(DATA / "common.dat"))
    assert [n.name for n in reparsed.walk()].count("towers_front_copy1") == 1
    remove_copies(added)
    apply_edits(pack, ROOTS, [])
    assert hashlib.sha256(pack.to_bytes()).hexdigest() == original
    assert remap_after_delete("r/17/2", "r/16") == "r/16/2"
    assert remap_after_delete("r/15", "r/16") == "r/15"
    assert remap_after_delete("r/16/1", "r/16") is None
