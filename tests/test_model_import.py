"""Imported models in a real stage: placement, materials, project storage, export, big models (needs HB_DATA)."""
from io import BytesIO
import os
from pathlib import Path
import shutil

import numpy as np
from PIL import Image
import pytest

from hbeditor.commands.document import Document
from hbeditor.io.project import load_project, save_project
from hbeditor.model.backend import BACKENDS, export_level
from hbeditor.model.native_nodes import NodeImport, apply_copies, material_templates
from hbtools import importers
from hbtools.reference import scale_reference

DATA = Path(os.environ.get("HB_DATA", ""))
pytestmark = pytest.mark.skipif(not (DATA / "level6.dat").is_file(),
                                reason="set HB_DATA to the original disc Data directory")


@pytest.fixture()
def data_dir(tmp_path):
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "level6.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, target / name)
    return target


@pytest.fixture()
def document(qtbot, data_dir):
    return Document(BACKENDS["native"].open_stage(data_dir, 1))


@pytest.fixture()
def tower(tmp_path, data_dir):
    """Tokyo's textured tower, written as a glTF binary like any outside tool would hand it over."""
    from hbtools import dat
    from hbtools.export import export_glb
    pack = dat.read_dat(data_dir / "level6.dat", common=data_dir / "common.dat")
    path = tmp_path / "tower.glb"
    export_glb(pack, path, object_name="tokyo_tower")
    return path


def prepared(path, scale=1.) -> importers.Model:
    return importers.cleaned(importers.oriented(importers.load_model(path), scale=scale))


def reread(project):
    from hbtools import dat
    files = export_level(project)
    common = dat.read_dat(project.data_dir / "common.dat")
    return dat.parse_dat(files["level1.dat"], common=common)


def test_imported_model_places_saves_and_exports(document, tower, tmp_path):
    model = prepared(tower, scale=.1)
    assert model.triangles > 100 and any(m.image for m in model.materials)
    key = document.add_import(importers.pack_model(model), "tower.glb", (2., 0., 10.), "Tower")
    assert key and document.selection == {key}
    item = document.node_items()[key]
    assert item.label == "Tower1"
    assert document.provider.meshes(key)  # drawn in the viewport
    entry = document.import_for(key)
    assert isinstance(entry, NodeImport) and entry.source == "tower.glb"
    # base centre at the requested spot
    lo, hi = model.bounds()
    assert np.allclose(lo[[0, 2]] + hi[[0, 2]], 0, atol=1e-5) and np.isclose(lo[1], 0)

    path = tmp_path / "lane.hbproj"
    save_project(path, document.project, {})
    project, _ = load_project(path)
    assert project.node_copies == document.project.node_copies

    level = reread(project)
    node = next(n for n in level.walk() if n.name == "Tower1")
    assert sum(len(p.corners) - 2 for p in node.mesh.polygons) == model.triangles
    names = {p.material.name for p in node.mesh.polygons}
    assert names and all(name.startswith("Tower1_") for name in names)
    assert np.allclose(np.asarray(node.matrix)[:3, 3], (2., 0., 10.), atol=1e-4)
    from hbeditor.model.native_textures import image_texture
    for polygon in node.mesh.polygons[:5]:
        assert image_texture(polygon.material).mipmaps()[0].shape[2] == 4


def test_imported_material_shows_the_models_picture(data_dir):
    from hbtools import dat
    from hbeditor.model.native_textures import image_texture
    pack = dat.read_dat(data_dir / "level1.dat", common=data_dir / "common.dat")
    picture = BytesIO()
    Image.new("RGBA", (16, 16), (0, 200, 0, 255)).save(picture, "PNG")
    model = importers.Model(np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0)], float), [(0, 1, 2)],
                            [np.zeros((3, 2))], [0], [importers.ModelMaterial("leaf", (1, 1, 1, 1),
                                                                               picture.getvalue())])
    flat = importers.Model(model.positions, model.faces, [None], [0],
                           [importers.ModelMaterial("paint", (0., 0., 1., 1.))])
    added = apply_copies(pack, [NodeImport("leafy", importers.pack_model(model)),
                                NodeImport("blue", importers.pack_model(flat))], [pack.roots[0].name])
    leaf, blue = (node.mesh.polygons[0].material for _, node, _ in added)
    assert leaf.name == "leafy_leaf" and blue.name == "blue_paint"
    assert np.allclose(leaf.colors[0, :3], 1)
    green = image_texture(leaf).mipmaps()[0]
    assert abs(int(green[..., 1].mean()) - 200) <= 2 and green[..., 0].max() == 0
    assert image_texture(blue).mipmaps()[0][..., 2].min() == 255
    # flat colours take the smallest texture, pictures the best one
    assert image_texture(blue).width * image_texture(blue).height <= image_texture(leaf).width ** 2


def test_tokyo_templates_follow_the_lanes_lighting(data_dir):
    from hbtools import dat
    pack = dat.read_dat(data_dir / "level6.dat", common=data_dir / "common.dat")
    best, texture, full = material_templates(pack)[0]
    assert full and texture.width == texture.height and not texture.flags[0]


def test_big_models_become_retail_sized_parts(data_dir):
    from hbtools import dat
    pack = dat.read_dat(data_dir / "level1.dat", common=data_dir / "common.dat")
    n = 90  # 8,100 positions, 7,921 quads: like the 15k-polygon fountain that vanished in one mesh (test 16)
    xs, zs = np.meshgrid(np.arange(n, dtype=float), np.arange(n, dtype=float))
    positions = np.column_stack([xs.ravel() * .05, np.zeros(n * n), zs.ravel() * .05])
    faces = [(i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1)
             for i in range(n - 1) for j in range(n - 1)]
    model = importers.Model(positions, faces, [None] * len(faces), [0] * len(faces),
                            [importers.ModelMaterial("grid")])
    [(_, node, _)] = apply_copies(pack, [NodeImport("grid", importers.pack_model(model))], [pack.roots[0].name])
    parts = node.children  # meshes can't have children: the parts sit under a copied retail group
    assert node.mesh is None and node.name == "grid"
    assert [p.name for p in parts][:2] == ["grid_part1", "grid_part2"] and len(parts) >= 6
    assert all(len(p.mesh.positions) <= importers.MESH_POSITIONS and len(p.mesh.polygons) <= importers.MESH_FACES
               for p in parts)
    assert sum(len(p.mesh.polygons) for p in parts) == len(faces)
    assert dat.parse_dat(pack.to_bytes(), common=pack.common)  # writes and reads back


def test_scale_reference_bakes_the_games_ball_and_pins(data_dir, tmp_path):
    from hbtools import dat
    common = dat.read_dat(data_dir / "common.dat")
    model = scale_reference(common)
    lo, hi = model.bounds()
    assert np.isclose(lo[1], 0, atol=1e-3) and np.isclose(hi[1], 1.5, atol=1e-3)
    assert {m.name for m in model.materials} >= {"ball_c", "pins_white"}
    assert all(m.image for m in model.materials)
    (tmp_path / "ref.glb").write_bytes(importers.write_glb(model))
    again = importers.load_model(tmp_path / "ref.glb")
    assert np.allclose(again.bounds(), (lo, hi), atol=1e-5)


def test_import_dialog_previews_with_scale_figures(qtbot, tower, data_dir):
    from hbtools import dat
    from hbeditor.views.model_import import ImportDialog
    common = dat.read_dat(data_dir / "common.dat")
    dialog = ImportDialog(importers.load_model(tower), "tower.glb", common)
    qtbot.addWidget(dialog)
    dialog.units.setCurrentIndex(dialog.units.findData(importers.UNITS["inches"]))
    dialog.refresh()
    assert "game units" in dialog.size.text() and not dialog.preview.pixmap().isNull()
    dialog.accept()
    assert dialog.prepared is not None and dialog.prepared.triangles > 100


def test_self_lighting_is_stored_applied_and_editable(document, tower, tmp_path):
    model = prepared(tower, scale=.1)
    key = document.add_import(importers.pack_model(model), "tower.glb", (0., 0., 10.), "Tower", glow=.7)
    assert document.import_for(key).glow == .7
    material = document.provider._added_copies[-1][1].mesh.polygons[0].material
    assert np.allclose(material.colors[1, :3], .7)
    document.set_import(key, glow=0.)
    assert document.import_for(key).glow == 0.
    document.undo.undo()
    assert document.import_for(key).glow == .7
    path = tmp_path / "lane.hbproj"
    save_project(path, document.project, {})
    assert load_project(path)[0].node_copies[-1].glow == .7
