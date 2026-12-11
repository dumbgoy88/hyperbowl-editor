"""Collision normals and world geometry of baked Classic level meshes."""
import hashlib
import os
from pathlib import Path

import numpy as np
import pytest

from hbtools.build import transformed_mesh
from hbtools.dat import parse_dat, read_dat
from hbeditor.commands.document import Document
from hbeditor.model.backend import BACKENDS
from hbeditor.model.native_nodes import (
    NodeCopy, NodeEdit, apply_copies, apply_edits, bake_rotations, editable_nodes, find,
    world_matrix,
)

DATA = Path(os.environ.get("HB_DATA", ""))
ROOTS = ["RegAlley_Castle_v1v1"]
pytestmark = pytest.mark.skipif(not (DATA / "level1.dat").is_file(),
                                reason="set HB_DATA to the original disc Data directory")


@pytest.fixture
def pack():
    return read_dat(DATA / "level1.dat")


def digest(pack):
    return hashlib.sha256(pack.to_bytes()).digest()


def unit_rows(values):
    return values / np.linalg.norm(values, axis=1, keepdims=True)


@pytest.mark.parametrize("x_scale", [2., -2.], ids=["scale", "mirror"])
def test_transform_retail_mesh(pack, x_scale):
    mesh = next(n.mesh for n in pack.walk() if n.name == "laine_one")
    original = digest(pack)
    # Shear as well as scale so even an axis-aligned face distinguishes the normal transform.
    linear = np.array([[x_scale, .5, 0], [0, 1, .25], [0, 0, 3]])
    twin = transformed_mesh(mesh, linear)
    points = mesh.positions @ linear.T
    np.testing.assert_allclose(twin.positions, points, atol=1e-5)
    np.testing.assert_allclose(twin.bounds, [points.min(0), points.max(0)], atol=1e-5)
    assert twin.radius == pytest.approx(np.linalg.norm(points, axis=1).max())
    assert twin.quantized_uvs is mesh.quantized_uvs
    assert twin.normal_count == mesh.normal_count > 0
    inverse = np.linalg.inv(linear)
    np.testing.assert_allclose(twin.normals, unit_rows(mesh.normals @ inverse), atol=4e-5)
    normals = np.array([p.normal for p in twin.polygons])
    expected = unit_rows(np.array([p.normal for p in mesh.polygons]) @ inverse)
    np.testing.assert_allclose(normals, expected, atol=1e-6)
    np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1, atol=1e-6)
    for old, new in zip(mesh.polygons, twin.polygons, strict=True):
        assert new.material is old.material
        corners = old.corners[::-1] if x_scale < 0 else old.corners
        np.testing.assert_array_equal(new.corners, corners)
        assert new.plane == pytest.approx(new.normal @ points[corners["position"][0]], abs=1e-5)
    assert digest(pack) == original


def towers(pack):
    return next(entry for entry in editable_nodes(pack, ROOTS).values()
                if entry[0].label == "towers_front")


def geometry(pack, path):
    """Capture the pre-bake geometry using the full ancestor transform at each path."""
    node = find(pack, path)
    matrix = world_matrix(pack, path)
    vertices = normals = None
    if node.mesh is not None:
        vertices = node.mesh.positions @ matrix[:3, :3].T + matrix[:3, 3]
        faces = np.array([p.normal for p in node.mesh.polygons])
        normals = unit_rows(faces @ np.linalg.inv(matrix[:3, :3]))
    result = {path: (vertices, normals)}
    for i, child in enumerate(node.children):
        if child is not None:
            result.update(geometry(pack, f"{path}/{i}"))
    return result


def check_baked(pack, expected):
    for path, (vertices, normals) in expected.items():
        matrix = world_matrix(pack, path)
        np.testing.assert_allclose(matrix[:3, :3], np.eye(3), atol=1e-6)
        if vertices is not None:
            mesh = find(pack, path).mesh
            np.testing.assert_allclose(mesh.positions + matrix[:3, 3], vertices, atol=1e-4, rtol=0)
            np.testing.assert_allclose([p.normal for p in mesh.polygons], normals, atol=1e-5)


def test_bake_group_with_shared_child_meshes(pack):
    item, group, _ = towers(pack)
    original = digest(pack)
    added = apply_copies(pack, [NodeCopy(item.path, "rotated_towers")])
    parent, twin, path = added[0]
    meshes = [n.mesh for n in group.walk() if n.mesh is not None]
    assert len(meshes) == 2
    assert [n.mesh for n in twin.walk() if n.mesh is not None] == meshes
    apply_edits(pack, ROOTS, [NodeEdit(path, item.pivot, (45., 0., 0.))])
    expected = geometry(pack, path)
    assert bake_rotations(pack, [path]) == 2
    check_baked(pack, expected)
    assert all(n.mesh not in meshes for n in twin.walk() if n.mesh is not None)
    parent.children.remove(twin)
    assert digest(pack) == original


@pytest.mark.parametrize("field", ["animation", "light_fields"])
def test_skip_whole_group_if_child_is_driven(pack, field, monkeypatch):
    item, group, _ = towers(pack)
    apply_edits(pack, ROOTS, [NodeEdit(item.path, item.pivot, (45., 0., 0.))])
    original = digest(pack)
    with monkeypatch.context() as patch:
        patch.setattr(list(group.walk())[-1], field, object())
        assert bake_rotations(pack, [item.path]) == 0
    assert digest(pack) == original


def test_translation_only_box_is_byte_identical_after_bake(pack):
    from hbeditor.model.native_nodes import NodePrimitive

    _, _, path = apply_copies(pack, [NodePrimitive("box_test", "box")], ROOTS)[0]
    assert apply_edits(pack, ROOTS, [NodeEdit(path, (8., 4., -2.))]) == 1
    original = digest(pack)
    assert bake_rotations(pack, [path]) == 0
    assert digest(pack) == original


@pytest.mark.parametrize("target", ["box", "towers_front"])
def test_export_rotated_node(qtbot, pack, target):
    backend = BACKENDS["native"]
    document = Document(backend.open_stage(DATA, 1))
    if target == "box":
        key = document.add_primitive("box", (8., 4., -2.))
        item = document.node_items()[key]
        apply_copies(pack, document.project.node_copies, ROOTS)
    else:
        item, _, _ = towers(pack)
    edit = NodeEdit(item.path, item.pivot, (45., 0., 0.))
    document.set_node_edits({item.path: edit}, "Tilt")
    assert apply_edits(pack, ROOTS, [edit]) == 1
    expected = geometry(pack, item.path)
    assert not np.allclose(world_matrix(pack, item.path)[:3, :3], np.eye(3))
    files = backend.export(document.project)
    exported = parse_dat(files["level1.dat"], common=read_dat(DATA / "common.dat"))
    check_baked(exported, expected)


def test_custom_pivot_drag_exports_manual_pose(qtbot, pack):
    from PySide6.QtCore import QPointF
    from hbeditor.viewport.gizmo import Drag
    from hbeditor.viewport.widget import GLViewport

    backend = BACKENDS["native"]
    document = Document(backend.open_stage(DATA, 1))
    view = GLViewport(document)
    qtbot.addWidget(view)
    item, _, _ = towers(pack)
    selected = next(i for i in view.items if document.node_items().get(i.id) == item)
    pivot = np.asarray(item.pivot) - [0., 3., 0.]
    drag = Drag("Rotate", 0, QPointF(10, 0), pivot, 1., (selected,), {})
    drag.update(QPointF(0, 10), lambda p: QPointF(*((p - pivot)[1:] * 10)), False)
    view.drag = drag
    view.commit_drag()
    assert document.undo.count() == 1
    manual = NodeEdit(item.path, tuple(pivot + [0, 0, 3]), (90., 0., 0.))
    apply_edits(pack, ROOTS, [manual])
    exported = parse_dat(backend.export(document.project)["level1.dat"], common=read_dat(DATA / "common.dat"))
    check_baked(exported, geometry(pack, item.path))
