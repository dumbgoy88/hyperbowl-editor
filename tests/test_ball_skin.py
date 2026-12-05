"""Ball skins: spherical UVs, picture fitting, export into common.dat, and project save/load."""
from dataclasses import replace
from io import BytesIO
import os
from pathlib import Path
import shutil

import numpy as np
import pytest
from PIL import Image

from hbeditor.io.project import load_project, save_project
from hbeditor.model.backend import BACKENDS, export_level
from hbeditor.model.ball_skin import BALL_NODES, BallSkin, fit_picture, spherical_uvs

DATA = Path(os.environ.get("HB_DATA", ""))
needs_data = pytest.mark.skipif(not (DATA / "common.dat").is_file(), reason="set HB_DATA to the original disc Data")


def png(width, height, color=(0, 56, 184, 255)) -> bytes:
    image = Image.new("RGBA", (width, height), (255, 255, 255, 255))
    image.paste(Image.new("RGBA", (width, height // 4), color), (0, 0))  # a band along the top edge
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def test_fit_picture_pads_with_edges_to_keep_proportions():
    fitted = np.asarray(fit_picture(png(200, 100), 64, 64, 1.))  # 2:1 picture on a 1:1 region
    assert fitted.shape == (64, 64, 4)
    assert (fitted[0, :, 2] > 150).all() and (fitted[0, :, 0] < 60).all()  # extended top rows stay blue
    assert (fitted[-1] > 240).all()  # extended bottom rows stay white


class Sphere:
    """A UV sphere's polygons as the engine stores them (corners with position indices)."""
    def __init__(self, rings=8, segments=16):
        from hbtools.dat import CORNER
        points = [(0., 1., 0.)]
        for ring in range(1, rings):
            phi = np.pi * ring / rings
            points += [(np.sin(phi) * np.sin(t), np.cos(phi), np.sin(phi) * np.cos(t))
                       for t in np.linspace(0, 2 * np.pi, segments, endpoint=False)]
        points.append((0., -1., 0.))
        self.positions = np.asarray(points, np.float32)
        self.polygons = []
        ring = lambda r, s: 1 + (r - 1) * segments + s % segments  # noqa: E731
        faces = [(0, ring(1, s + 1), ring(1, s)) for s in range(segments)]
        faces += [(ring(r, s), ring(r, s + 1), ring(r + 1, s + 1), ring(r + 1, s))
                  for r in range(1, rings - 1) for s in range(segments)]
        faces += [(ring(rings - 1, s), ring(rings - 1, s + 1), len(points) - 1) for s in range(segments)]
        for face in faces:
            corners = np.zeros(len(face), CORNER)
            corners["position"] = face
            self.polygons.append(type("P", (), {"corners": corners})())


@pytest.mark.parametrize("repeats", [1, 2])
def test_spherical_uvs_wrap_once_per_repeat_without_seam_smear(repeats):
    sphere = Sphere()
    uvs, indices = spherical_uvs(sphere, repeats)
    assert len(uvs) == sum(len(p.corners) for p in sphere.polygons)
    for index in indices:
        u = uvs[index, 0]
        assert np.ptp(u) <= repeats / 16 * 1.5 + 1e-6  # no polygon spans the whole texture (seam handled)
    assert uvs[:, 1].min() == pytest.approx(0, abs=1e-6) and uvs[:, 1].max() == pytest.approx(1, abs=1e-6)
    centres = np.array([uvs[index, 0].mean() % repeats for index in indices])
    assert np.ptp(centres) > repeats * .8  # faces cover the full way around


@pytest.fixture()
def project(tmp_path):
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc"):
        shutil.copy(DATA / name, target / name)
    return BACKENDS["native"].open_stage(target, 1)


@needs_data
def test_ball_skin_exports_common_dat_with_only_the_balls_changed(project):
    from hbtools import dat

    from hbeditor.model.native_nodes import find
    from hbeditor.model.native_textures import image_texture
    skin = BallSkin(png(300, 200), 2)
    files = BACKENDS["native"].export(replace(project, ball_skin=skin))
    assert set(files) == {"v5-regalleyscene1.enc", "level1.dat", "common.dat"}
    original = dat.read_dat(project.data_dir / "common.dat")
    common = dat.parse_dat(files["common.dat"])
    level = dat.parse_dat(files["level1.dat"], common=common)  # the level still resolves against it
    assert level.roots[0].name == "regalley_castle_v1v1"
    for path in BALL_NODES:
        mesh, before = find(common, path).mesh, find(original, path).mesh
        assert mesh.uv_count == sum(len(p.corners) for p in mesh.polygons)
        assert 0 <= mesh.uvs[:, 1].min() and mesh.uvs[:, 1].max() <= 1.0001
        texture, old = image_texture(mesh.polygons[0].material), image_texture(before.polygons[0].material)
        assert (texture.width, texture.height, len(texture.mipmaps())) == (old.width, old.height,
                                                                          len(old.mipmaps()))
        top = texture.mipmaps()[0][0]
        assert (top[:, 2] > 150).all() and (top[:, 0] < 60).all()  # the picture's blue top band
        assert np.array_equal(mesh.positions, before.positions)
        assert (mesh.polygons[0].material.colors[1, :3] == 0).all()  # no coloured glow over the picture
    # Everything else is untouched: the same texture count and the trophy still has its own texture.
    trophy = find(common, "trophy_winner_v7v7/1/1").mesh
    assert np.array_equal(trophy.uvs, find(original, "trophy_winner_v7v7/1/1").mesh.uvs)
    assert export_level(project).keys() == {"level1.dat"}  # no skin: common.dat isn't written


@needs_data
def test_ball_skin_survives_save_and_load(project, tmp_path):
    skin = BallSkin(png(64, 32), 1)
    path = tmp_path / "skin.hbproj"
    save_project(path, replace(project, ball_skin=skin), {})
    loaded, _ = load_project(path)
    assert loaded.ball_skin == skin
