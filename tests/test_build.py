"""New meshes and nodes (model import / primitives)."""
import os
from pathlib import Path

import numpy as np
import pytest

from hbtools.build import PRIMITIVES, TILE, box, build_mesh, find_template, object_node
from hbtools.dat import DatError, parse_dat, read_dat

DATA = Path(os.environ.get("HB_DATA", ""))


def test_box_faces_point_outward_and_store_clockwise():
    positions, faces, uvs = box((2, 4, 6), (1, 2, 3))
    mesh = build_mesh("box", positions, faces, corner_uvs=uvs)
    assert len(mesh.polygons) == 6
    center = np.array([1, 2, 3])
    for polygon in mesh.polygons:
        loop = mesh.positions[polygon.corners["position"]]
        assert np.dot(polygon.normal, loop.mean(0) - center) > 0, "normal points outward"
        assert np.isclose(polygon.plane, np.dot(polygon.normal, loop[0]))
        # stored loop is clockwise against the normal: its own Newell normal points the other way
        n = np.zeros(3)
        for a, b in zip(loop, np.roll(loop, -1, 0)):
            n += np.cross(a, b)
        assert np.dot(n, polygon.normal) < 0
    np.testing.assert_allclose(mesh.bounds, [[0, 0, 0], [2, 4, 6]])
    assert mesh.normal_count == 0


def test_limits_and_degenerates():
    with pytest.raises(DatError):
        build_mesh("big", np.zeros((70000, 3)), [(0, 1, 2)])
    mesh = build_mesh("flat", [(0, 0, 0), (1, 0, 0), (2, 0, 0)], [(0, 1, 2)])
    assert mesh.polygons == []


@pytest.mark.skipif(not (DATA / "level1.dat").is_file(), reason="set HB_DATA")
def test_new_cube_node_round_trips_in_a_level_pack():
    common = read_dat(DATA / "common.dat")
    pack = read_dat(DATA / "level1.dat", common=common)
    root = pack.roots[0]
    stone = next(m for n in pack.walk() if n.mesh for m in [p.material for p in n.mesh.polygons]
                 if m is not None and m.name == "a_clay_tone_v1v1")
    positions, faces, uvs = box((2, 2, 2), (0, 1, 0))
    mesh = build_mesh("hb_cube", positions, faces, corner_uvs=uvs, materials=[stone] * 6)
    root.children.append(object_node(find_template(pack), "hb_cube", mesh))
    data = pack.to_bytes()
    again = parse_dat(data, common=common)
    cube = next(n for n in again.walk() if n.name == "hb_cube")
    assert cube.mesh is not None and len(cube.mesh.polygons) == 6
    assert {p.material.name for p in cube.mesh.polygons} == {"a_clay_tone_v1v1"}
    np.testing.assert_allclose(cube.mesh.positions, positions, atol=1e-6)
    assert {tuple(np.round(uv, 3)) for uv in cube.mesh.uvs} == {(0, 1), (1, 1), (1, 0), (0, 0)}
    import hashlib  # digests, not bytes: a failing bytes == makes pytest build a huge diff
    assert hashlib.sha256(again.to_bytes()).digest() == hashlib.sha256(data).digest()


@pytest.mark.parametrize("kind", ["box", "ramp", "plane", "cylinder"])
def test_primitives_face_outward(kind):
    positions, faces, uvs = PRIMITIVES[kind]((2, 1, 4), (0, 0, 0))
    mesh = build_mesh(kind, positions, faces, corner_uvs=uvs)
    assert len(mesh.polygons) == len(faces)
    if kind != "plane":
        for polygon in mesh.polygons:
            loop = mesh.positions[polygon.corners["position"]]
            assert np.dot(polygon.normal, loop.mean(0)) > -1e-6, f"{kind} face points inward"
    else:
        assert np.allclose(mesh.polygons[0].normal, (0, 1, 0))


@pytest.mark.parametrize("kind", PRIMITIVES)
def test_primitive_uvs_tile_at_world_scale(kind):
    positions, faces, uvs = PRIMITIVES[kind]((3, 10, 7), (5, 2, -4))
    for face, uv in zip(faces, uvs, strict=True):
        points = positions[list(face)]
        distances = np.linalg.norm(points[:, None] - points, axis=2)
        uv_distances = np.linalg.norm(uv[:, None] - uv, axis=2)
        np.testing.assert_allclose(uv_distances, distances / TILE)
    if kind == "cylinder":
        sides = uvs[:-2]
        for left, right in zip(sides, sides[1:]):
            np.testing.assert_allclose(left[[3, 2]], right[[0, 1]])
