"""Prefabs from other packs, removing original geometry, and transform helpers (needs HB_DATA)."""
import hashlib
import os
from pathlib import Path
import shutil

import numpy as np
import pytest

from hbeditor.commands.document import Document
from hbeditor.io.project import load_project, save_project
from hbeditor.model.backend import BACKENDS, export_level
from hbeditor.model.native_nodes import NodePrefab, find

DATA = Path(os.environ.get("HB_DATA", ""))
pytestmark = pytest.mark.skipif(not (DATA / "level6.dat").is_file(),
                                reason="set HB_DATA to the original disc Data directory")


@pytest.fixture()
def data_dir(tmp_path):
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "level2.dat", "level6.dat", "common.dat", "v5-regalleyscene1.enc",
                 "v5-commonscenes.enc"):
        shutil.copy(DATA / name, target / name)
    return target


@pytest.fixture()
def document(qtbot, data_dir):
    return Document(BACKENDS["native"].open_stage(data_dir, 1))


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def triangles(node) -> int:
    return sum(len(p.corners) - 2 for n in node.walk() if n.mesh is not None for p in n.mesh.polygons)


def reread(document):
    from hbtools import dat
    files = export_level(document.project)
    common = dat.read_dat(document.project.data_dir / "common.dat")
    return dat.parse_dat(files["level1.dat"], common=common)


def test_prefabs_from_other_packs_place_save_and_export(document, tmp_path):
    vase = document.add_prefab(2, "vase", (3., 0., 12.), "Vase")
    bus = document.add_prefab(6, "tokyo_bus_collision", (-4., 0., 12.), "Bus")
    pin = document.add_prefab(0, "real_pin", (0., 0., 9.), "Pin")
    assert vase and bus and pin and document.selection == {pin}
    items = document.node_items()
    assert [items[k].label for k in (vase, bus, pin)] == ["Vase1", "Bus1", "Pin1"]
    # The base (bottom centre) lands where asked; the instance pivot is the bounds centre above it.
    assert np.allclose(np.asarray(items[vase].pivot)[[0, 2]], (3., 12.), atol=1e-3)
    assert document.provider.meshes(vase)

    pack = reread(document)
    by_name = {n.name: n for n in pack.roots[0].children if n is not None}
    assert triangles(by_name["Bus1"]) == 128 and triangles(by_name["Vase1"]) == 260
    assert triangles(by_name["Pin1"]) > 0

    path = tmp_path / "p.hbproj"
    save_project(path, document.project, {})
    project, _ = load_project(path)
    assert project.node_copies == document.project.node_copies
    assert all(isinstance(c, NodePrefab) for c in project.node_copies)

    document.undo.undo()  # pin gone
    assert pin not in document.node_items()


def test_repeated_prefabs_share_resources(document):
    document.add_prefab(6, "tokyo_bus_collision", (0., 0., 10.))
    document.add_prefab(6, "tokyo_bus_collision", (5., 0., 10.))
    pack = reread(document)
    a, b = [n for n in pack.roots[0].children if n is not None and n.name.startswith("tokyo_bus_collision")]
    mesh = lambda node: next(n.mesh for n in node.walk() if n.mesh is not None)  # noqa: E731
    assert mesh(a) is mesh(b)


def test_same_stage_and_deleted_prefab(document):
    before = len(document.project.node_copies)
    key = document.add_prefab(1, "regalley_castle_v1v1/1", (0., 0., 20.), "Tower")
    assert key
    document.select({key})
    assert document.delete_nodes()
    assert len(document.project.node_copies) == before


def test_remove_and_restore_original_geometry(document):
    key, item = next((k, v) for k, v in document.node_items().items() if v.label == "towers_front")
    document.select({key})
    assert document.delete_nodes()
    assert document.project.removed_nodes == (item.path,)
    assert key not in {i.id for i in document.instances()}
    assert not document.can_expand(key)
    pack = reread(document)
    node = find(pack, item.path)
    assert node is not None and node.name == "towers_front" and triangles(node) == 0
    document.undo.undo()
    assert document.project.removed_nodes == ()
    document.remove_geometry({key})
    assert document.restore_geometry() == 1


def test_array_reset_and_move(document):
    key, item = next((k, v) for k, v in document.node_items().items() if v.label == "towers_front")
    document.select({key})
    keys = document.duplicate_array(3, (0., 0., 10.), (0., 15., 0.))
    assert len(keys) == 3 and document.selection == set(keys)
    poses = [document.node_pose(k) for k in keys]
    assert [p.position[2] - item.pivot[2] for p in poses] == pytest.approx([10., 20., 30.])
    assert [p.rotation[1] for p in poses] == pytest.approx([15., 30., 45.])
    document.move_nodes({keys[0]: (1., 0., 0.)}, "Nudge")
    assert document.node_pose(keys[0]).position[0] == pytest.approx(item.pivot[0] + 1)
    document.reset_transform({keys[0]})
    assert document.node_pose(keys[0]).position == pytest.approx(item.pivot)
    pack = reread(document)
    assert sum(1 for n in pack.roots[0].children if n is not None and n.name.startswith("towers_front_copy")) == 3


@pytest.mark.parametrize("browse", [False, True], ids=["catalog", "pack-tree"])
def test_prefab_item_survives_reset_during_activation(document, qtbot, browse):
    import shiboken6
    from hbeditor.views.prefabs import BROWSE, PrefabPanel

    panel = PrefabPanel(document)
    qtbot.addWidget(panel)
    if browse:
        panel.category.setCurrentText(BROWSE)
        root = panel.tree.topLevelItem(0)
        assert root.childCount() == 0
        root.setExpanded(True)
        assert shiboken6.isValid(root)
        item = root.child(0)
        root.setExpanded(False)
        root.setExpanded(True)
        assert root.child(0) is item
        panel.tree.setCurrentItem(item)
    else:
        item = panel.list.item(0)
        panel.list.setCurrentItem(item)

    panel.place_requested.connect(lambda *_: document.open(document.project))
    if browse:
        panel.tree.itemDoubleClicked.emit(item, 0)
    else:
        panel.list.itemDoubleClicked.emit(item)
    assert shiboken6.isValid(item)
    qtbot.waitUntil(lambda: not shiboken6.isValid(item))
