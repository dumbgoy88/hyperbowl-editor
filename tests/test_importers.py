"""Model importers (OBJ, glTF, STL, PLY, FBX, COLLADA), shaping, storage and the scale reference (no game data)."""
import base64
from io import BytesIO
import json
import struct
import zlib

import numpy as np
import pytest
from PIL import Image

from hbtools import importers
from hbtools.importers import Model, ModelMaterial, cleaned, load_model, oriented, pack_model, split, unpack_model
from hbtools.reference import BALL_RADIUS, scale_figures, scale_reference


def png(color=(255, 0, 0, 255), size=(4, 4)) -> bytes:
    out = BytesIO()
    Image.new("RGBA", size, color).save(out, "PNG")
    return out.getvalue()


def area(model: Model) -> float:
    return sum(np.linalg.norm(np.cross(p := model.positions[list(f)], np.roll(p, -1, axis=0)).sum(0)) / 2
               for f in model.faces)


def normals_out(model: Model, centre) -> bool:
    """Every face's CCW normal points away from `centre` (a convex model)."""
    for face in model.faces:
        points = model.positions[list(face)]
        normal = np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0)
        if np.linalg.norm(normal) > 1e-9 and np.dot(normal, points.mean(0) - centre) <= 0:
            return False
    return True


CUBE_OBJ = """# unit cube, quads, CCW from outside
mtllib cube.mtl
v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
v 0 0 1
v 1 0 1
v 1 1 1
v 0 1 1
vt 0 0
vt 1 0
vt 1 1
vt 0 1
usemtl red
f 1/1 4/4 3/3 2/2
f 5/1 6/2 7/3 8/4
f 1/1 2/2 6/3 5/4
usemtl picture
f 4 8 7 3
f -8 -4 -1 -5
f 2 3 7 6
"""


def test_obj_with_mtl_texture_and_negative_indices(tmp_path):
    (tmp_path / "cube.obj").write_text(CUBE_OBJ)
    (tmp_path / "cube.mtl").write_text("newmtl red\nKd 1 0 0\nnewmtl picture\nKd 1 1 1\nmap_Kd -s 1 1 1 Pic.PNG\n")
    (tmp_path / "pic.png").write_bytes(png((0, 255, 0, 255)))  # found case-insensitively
    model = load_model(tmp_path / "cube.obj")
    assert len(model.faces) == 6 and model.triangles == 12
    assert [m.name for m in model.materials] == ["red", "picture"]
    assert model.materials[0].color[:3] == (1., 0., 0.) and model.materials[1].image is not None
    assert model.face_materials == [0, 0, 0, 1, 1, 1]
    assert model.faces[4] == (0, 4, 7, 3)  # f -8 -4 -1 -5
    assert np.allclose(model.uvs[0][0], (0, 1))  # OBJ v up -> game v down
    assert normals_out(model, (.5, .5, .5))


def test_obj_missing_texture_warns(tmp_path):
    (tmp_path / "cube.obj").write_text(CUBE_OBJ)
    (tmp_path / "cube.mtl").write_text("newmtl red\nKd 1 0 0\nnewmtl picture\nmap_Kd gone.png\n")
    model = load_model(tmp_path / "cube.obj")
    assert any("gone.png" in w for w in model.warnings)


def test_obj_renamed_mtl_and_unmapped_materials(tmp_path):
    """TrenchBroom exports: mtllib names a file that was renamed, and its materials have no map_Kd lines."""
    (tmp_path / "level.obj").write_text(CUBE_OBJ.replace("mtllib cube.mtl", "mtllib _level.mtl")
                                        .replace("usemtl picture", "usemtl qtex/Q1EX_026"))
    (tmp_path / "level.mtl").write_text("newmtl red\nKd 1 0 0\nnewmtl qtex/Q1EX_026\n")
    (tmp_path / "textures" / "qtex").mkdir(parents=True)
    (tmp_path / "textures" / "qtex" / "Q1EX_026.png").write_bytes(png((0, 255, 0, 255)))
    model = load_model(tmp_path / "level.obj")
    assert model.materials[0].color[:3] == (1., 0., 0.) and model.materials[0].image is None
    assert model.materials[1].image is not None
    assert any("used level.mtl" in w for w in model.warnings)
    # the pictures dumped flat beside the model are found too
    (tmp_path / "textures" / "qtex" / "Q1EX_026.png").unlink()
    (tmp_path / "Q1EX_026.png").write_bytes(png((0, 0, 255, 255)))
    assert load_model(tmp_path / "level.obj").materials[1].image is not None


def test_obj_pixel_uvs_without_map_are_rescaled(tmp_path):
    """TrenchBroom writes UVs in pixels for a texture it couldn't load (and no map_Kd); divide by the picture size."""
    from PIL import Image
    quad = "v 0 0 0\nv 64 0 0\nv 64 32 0\nv 0 32 0\nvt 0 0\nvt 128 0\nvt 128 64\nvt 0 64\n"
    (tmp_path / "level.obj").write_text("mtllib level.mtl\n" + quad + "usemtl qtex/WALL\nf 1/1 2/2 3/3 4/4\n"
                                        "usemtl plain\nf 1/1 3/3 4/4\n")
    (tmp_path / "level.mtl").write_text("newmtl qtex/WALL\nnewmtl plain\nKd 1 0 0\n")
    Image.new("RGB", (64, 32)).save(tmp_path / "WALL.png")
    model = load_model(tmp_path / "level.obj")
    assert np.allclose(np.ptp(model.uvs[0], axis=0), (2, 2))  # 128x64 pixels on a 64x32 picture = 2x2 repeats
    assert np.allclose(np.ptp(model.uvs[1], axis=0), (128, 64))  # no picture found: left alone
    assert any("pixels" in w for w in model.warnings)
    # ordinary 0-1 UVs on an unmapped material are not touched
    (tmp_path / "level.obj").write_text((tmp_path / "level.obj").read_text().replace("128", "1").replace(" 64\n", " 1\n"))
    model = load_model(tmp_path / "level.obj")
    assert np.allclose(np.ptp(model.uvs[0], axis=0), (1, 1))


def test_obj_pixel_uvs_with_stale_map_are_rescaled(tmp_path):
    """A new TrenchBroom export (pixel UVs) paired with an older MTL that does name the textures."""
    from PIL import Image
    quad = "v 0 0 0\nv 6.4 0 0\nv 6.4 3.2 0\nv 0 3.2 0\nvt 0 0\nvt 128 0\nvt 128 64\nvt 0 64\n"
    (tmp_path / "level.obj").write_text("mtllib level.mtl\n" + quad + "usemtl qtex/WALL\nf 1/1 2/2 3/3 4/4\n")
    (tmp_path / "level.mtl").write_text("newmtl qtex/WALL\nmap_Kd textures/qtex/WALL.png\n")
    (tmp_path / "textures" / "qtex").mkdir(parents=True)
    Image.new("RGB", (64, 32)).save(tmp_path / "textures" / "qtex" / "WALL.png")
    assert np.allclose(np.ptp(load_model(tmp_path / "level.obj").uvs[0], axis=0), (2, 2))


def gltf_document(buffer: bytes) -> dict:
    """A triangle quad (two triangles), translated and turned 90 degrees about Y, with a textured material."""
    return {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"translation": [10, 0, 0], "children": [1]},
                  {"rotation": [0, np.sin(np.pi / 4), 0, np.cos(np.pi / 4)], "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
        "materials": [{"name": "tiles", "pbrMetallicRoughness": {
            "baseColorFactor": [1, .5, 1, 1], "baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}],
        "images": [{"uri": "data:image/png;base64," + base64.b64encode(png()).decode()}],
        "buffers": [{"uri": "data:application/octet-stream;base64," + base64.b64encode(buffer).decode(),
                     "byteLength": len(buffer)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 48},
                        {"buffer": 0, "byteOffset": 48, "byteLength": 32},
                        {"buffer": 0, "byteOffset": 80, "byteLength": 12}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
                      {"bufferView": 1, "componentType": 5126, "count": 4, "type": "VEC2"},
                      {"bufferView": 2, "componentType": 5123, "count": 6, "type": "SCALAR"}],
    }


def test_gltf_node_transforms_materials_and_data_uris(tmp_path):
    positions = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], "<f4")
    uvs = np.array([(0, 1), (1, 1), (1, 0), (0, 0)], "<f4")
    indices = np.array([0, 1, 2, 0, 2, 3], "<u2")
    buffer = positions.tobytes() + uvs.tobytes() + indices.tobytes()
    (tmp_path / "quad.gltf").write_text(json.dumps(gltf_document(buffer)))
    model = load_model(tmp_path / "quad.gltf")
    assert model.triangles == 2 and len(model.materials) == 1
    assert model.materials[0].name == "tiles" and model.materials[0].color == (1., .5, 1., 1.)
    assert model.materials[0].image == png()
    # +X turned 90 degrees about Y points to -Z, then moved +10 in X
    assert np.allclose(model.positions[1], (10, 0, -1), atol=1e-6)
    assert np.allclose(model.uvs[0], uvs[[0, 1, 2]])  # glTF UVs are already v-down


def test_glb_round_trip_keeps_geometry_winding_and_pictures(tmp_path):
    model = scale_reference()
    model.materials[0].image = png((10, 20, 30, 255))
    data = importers.write_glb(model)
    assert data[:4] == b"glTF"
    (tmp_path / "ref.glb").write_bytes(data)
    read = load_model(tmp_path / "ref.glb")
    assert np.allclose(read.bounds(), model.bounds(), atol=1e-5)
    assert np.isclose(area(read), area(model))  # (zero-area halves of pole quads are dropped)
    assert read.materials[0].image is not None and len(read.materials) == len(model.materials)
    ball = np.array([0, BALL_RADIUS, 3.])
    ball_faces = Model(read.positions, [f for f in read.faces if np.linalg.norm(read.positions[f[0]] - ball) < .5])
    assert ball_faces.faces and normals_out(ball_faces, ball)


def test_obj_writer_round_trip(tmp_path):
    model = scale_reference()
    model.materials[2].image = png((0, 0, 255, 128))
    files = importers.write_obj(model, tmp_path / "ref.obj")
    assert {f.suffix for f in files} == {".obj", ".mtl", ".png"}
    read = load_model(tmp_path / "ref.obj")
    assert len(read.faces) == len(model.faces) and np.allclose(read.bounds(), model.bounds(), atol=1e-5)
    assert read.materials[2].image is not None


def test_stl_ascii_and_binary_weld_vertices(tmp_path):
    triangles = np.array([[(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(1, 0, 0), (1, 1, 0), (0, 1, 0)]], "<f4")
    text = "solid quad\n" + "".join(
        "facet normal 0 0 1\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in t)
        + "endloop\nendfacet\n" for t in triangles) + "endsolid quad\n"
    (tmp_path / "a.stl").write_text(text)
    binary = bytes(80) + struct.pack("<I", 2) + b"".join(
        np.zeros(3, "<f4").tobytes() + t.tobytes() + b"\0\0" for t in triangles)
    (tmp_path / "b.stl").write_bytes(binary)
    for name in ("a.stl", "b.stl"):
        model = load_model(tmp_path / name)
        assert model.triangles == 2 and len(model.positions) == 4  # shared corners welded


def test_ply_ascii_and_binary_with_uvs_and_colours(tmp_path):
    header = ("ply\nformat {fmt} 1.0\nelement vertex 4\nproperty float x\nproperty float y\nproperty float z\n"
              "property float s\nproperty float t\nproperty uchar red\nproperty uchar green\nproperty uchar blue\n"
              "element face 1\nproperty list uchar int vertex_indices\nend_header\n")
    rows = [(0, 0, 0, 0, 0), (1, 0, 0, 1, 0), (1, 1, 0, 1, 1), (0, 1, 0, 0, 1)]
    ascii_body = "".join(f"{x} {y} {z} {s} {t} 255 0 0\n" for x, y, z, s, t in rows) + "4 0 1 2 3\n"
    (tmp_path / "a.ply").write_text(header.format(fmt="ascii") + ascii_body)
    body = b"".join(struct.pack("<5f3B", *r, 255, 0, 0) for r in rows) + struct.pack("<B4i", 4, 0, 1, 2, 3)
    (tmp_path / "b.ply").write_bytes(header.format(fmt="binary_little_endian").encode() + body)
    for name in ("a.ply", "b.ply"):
        model = load_model(tmp_path / name)
        assert model.faces == [(0, 1, 2, 3)]
        assert np.allclose(model.uvs[0][2], (1, 0))  # flipped v
        assert model.materials[0].color[:3] == (1., 0., 0.)


# ------------------------------------------------------------------------------------------ FBX
def fbx_node(name: str, props=(), children=(), offset=0) -> bytes:
    encoded = b""
    for kind, value in props:
        if kind == "S":
            raw = value.encode()
            encoded += b"S" + struct.pack("<I", len(raw)) + raw
        elif kind in "dli":
            array = np.asarray(value, {"d": "<f8", "l": "<i8", "i": "<i4"}[kind])
            packed = zlib.compress(array.tobytes())
            encoded += kind.encode() + struct.pack("<III", len(array), 1, len(packed)) + packed
        else:
            encoded += kind.encode() + struct.pack({"L": "<q", "D": "<d", "I": "<i"}[kind], value)
    start = offset + 13 + len(name)
    body = encoded
    at = start + len(encoded)
    for child in children:
        data = child(at)
        body += data
        at += len(data)
    if children:
        body += bytes(13)
    end = offset + 13 + len(name) + len(body)
    return struct.pack("<IIIB", end, len(props), len(encoded), len(name)) + name.encode() + body


def node(name, props=(), children=()):
    return lambda offset: fbx_node(name, props, children, offset)


def p70(*entries):
    return node("Properties70", (), [node("P", [("S", n), ("S", t), ("S", ""), ("S", "A"), *v]) for n, t, v in entries])


def write_fbx(path) -> None:
    quad = [0, 1, 2, ~3]  # one quad (negative ends the polygon)
    objects = node("Objects", (), [
        node("Geometry", [("L", 10), ("S", "quad\x00\x01Geometry"), ("S", "Mesh")], [
            node("Vertices", [("d", [0, 0, 0, 100, 0, 0, 100, 100, 0, 0, 100, 0])]),
            node("PolygonVertexIndex", [("i", quad)]),
            node("LayerElementUV", [("I", 0)], [
                node("MappingInformationType", [("S", "ByPolygonVertex")]),
                node("ReferenceInformationType", [("S", "IndexToDirect")]),
                node("UV", [("d", [0, 0, 1, 0, 1, 1, 0, 1])]),
                node("UVIndex", [("i", [0, 1, 2, 3])])]),
            node("LayerElementMaterial", [("I", 0)], [
                node("MappingInformationType", [("S", "AllSame")]),
                node("Materials", [("i", [0])])])]),
        node("Model", [("L", 20), ("S", "Quad\x00\x01Model"), ("S", "Mesh")], [
            p70(("Lcl Translation", "Lcl Translation", [("D", 0.), ("D", 0.), ("D", 500.)]),
                ("Lcl Rotation", "Lcl Rotation", [("D", 0.), ("D", 0.), ("D", 90.)]))]),
        node("Material", [("L", 30), ("S", "Blue\x00\x01Material"), ("S", "")], [
            p70(("DiffuseColor", "Color", [("D", 0.), ("D", 0.), ("D", 1.)]))]),
    ])
    settings = node("GlobalSettings", (), [p70(("UpAxis", "int", [("I", 2)]),
                                               ("UnitScaleFactor", "double", [("D", 1.)]))])
    connections = node("Connections", (), [
        node("C", [("S", "OO"), ("L", 20), ("L", 0)]),
        node("C", [("S", "OO"), ("L", 10), ("L", 20)]),
        node("C", [("S", "OO"), ("L", 30), ("L", 20)])])
    data = b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", 7400)
    for top in (settings, objects, connections):
        data += top(len(data))
    path.write_bytes(data + bytes(13))


def test_fbx_binary_geometry_units_transforms_and_materials(tmp_path):
    write_fbx(tmp_path / "quad.fbx")
    model = load_model(tmp_path / "quad.fbx")
    assert model.up == "Z" and model.faces == [(0, 1, 2, 3)]
    # centimetres -> metres; turned 90 degrees about Z; moved 5 m along Z
    assert np.allclose(model.positions[1], (0, 1, 5), atol=1e-9)
    assert np.allclose(model.positions[2], (-1, 1, 5), atol=1e-9)
    assert model.materials[0].name == "Blue" and model.materials[0].color == (0., 0., 1., 1.)
    assert np.allclose(model.uvs[0][0], (0, 1))


def test_ascii_fbx_is_refused_with_a_hint(tmp_path):
    (tmp_path / "a.fbx").write_text("; FBX 7.4.0 project file\nFBXHeaderExtension:  {\n}\n")
    with pytest.raises(importers.ModelError, match="ASCII"):
        load_model(tmp_path / "a.fbx")


# ------------------------------------------------------------------------------------------ COLLADA
DAE = """<?xml version="1.0"?>
<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
 <asset><unit meter="0.0254" name="inch"/><up_axis>Z_UP</up_axis></asset>
 <library_images><image id="pic"><init_from>pic.png</init_from></image></library_images>
 <library_effects>
  <effect id="fx-red"><profile_COMMON><technique sid="t"><lambert>
   <diffuse><color>1 0 0 1</color></diffuse></lambert></technique></profile_COMMON></effect>
  <effect id="fx-pic"><profile_COMMON>
   <newparam sid="pic-surface"><surface type="2D"><init_from>pic</init_from></surface></newparam>
   <newparam sid="pic-sampler"><sampler2D><source>pic-surface</source></sampler2D></newparam>
   <technique sid="t"><phong><diffuse><texture texture="pic-sampler" texcoord="UV"/></diffuse></phong></technique>
  </profile_COMMON></effect>
 </library_effects>
 <library_materials>
  <material id="red" name="Red"><instance_effect url="#fx-red"/></material>
  <material id="tex" name="Picture"><instance_effect url="#fx-pic"/></material>
 </library_materials>
 <library_geometries><geometry id="g"><mesh>
  <source id="g-pos"><float_array id="g-pos-a" count="12">0 0 0 10 0 0 10 10 0 0 10 0</float_array>
   <technique_common><accessor source="#g-pos-a" count="4" stride="3"/></technique_common></source>
  <source id="g-uv"><float_array id="g-uv-a" count="8">0 0 1 0 1 1 0 1</float_array>
   <technique_common><accessor source="#g-uv-a" count="4" stride="2"/></technique_common></source>
  <vertices id="g-v"><input semantic="POSITION" source="#g-pos"/></vertices>
  <triangles material="m1" count="1"><input semantic="VERTEX" source="#g-v" offset="0"/>
   <input semantic="TEXCOORD" source="#g-uv" offset="1" set="0"/><p>0 0 1 1 2 2</p></triangles>
  <polylist material="m2" count="1"><input semantic="VERTEX" source="#g-v" offset="0"/>
   <input semantic="TEXCOORD" source="#g-uv" offset="1" set="0"/><vcount>4</vcount><p>0 0 1 1 2 2 3 3</p></polylist>
 </mesh></geometry></library_geometries>
 <library_visual_scenes><visual_scene id="s"><node id="n"><translate>0 0 100</translate>
  <instance_geometry url="#g"><bind_material><technique_common>
   <instance_material symbol="m1" target="#red"/><instance_material symbol="m2" target="#tex"/>
  </technique_common></bind_material></instance_geometry></node></visual_scene></library_visual_scenes>
 <scene><instance_visual_scene url="#s"/></scene>
</COLLADA>
"""


def test_collada_units_bindings_and_textures(tmp_path):
    (tmp_path / "m.dae").write_text(DAE)
    (tmp_path / "pic.png").write_bytes(png((0, 0, 255, 255)))
    model = load_model(tmp_path / "m.dae")
    assert model.up == "Z" and [len(f) for f in model.faces] == [3, 4]
    assert np.allclose(model.positions[1], (.254, 0, 2.54))  # inches -> metres, translated 100 in
    names = [model.materials[i].name for i in model.face_materials]
    assert names == ["Red", "Picture"]
    assert model.materials[model.face_materials[1]].image == png((0, 0, 255, 255))


# ------------------------------------------------------------------------------------------ shaping
def test_oriented_converts_z_up_scales_and_grounds():
    model = Model(np.array([(0, 0, 0), (2, 0, 0), (2, 0, 4), (0, 3, 4)], float), [(0, 1, 2, 3)], [None], [-1])
    shaped = oriented(model, scale=2., up="Z")
    lo, hi = shaped.bounds()
    assert np.allclose(lo, (-2, 0, -3)) and np.allclose(hi, (2, 8, 3))
    # a proper rotation keeps the winding: the face normal turns with the model
    points = shaped.positions[list(shaped.faces[0])]
    original = model.positions[list(model.faces[0])]
    n0 = np.cross(original, np.roll(original, -1, 0)).sum(0)
    n1 = np.cross(points, np.roll(points, -1, 0)).sum(0)
    assert np.allclose(n1 / np.linalg.norm(n1), np.array([n0[0], n0[2], -n0[1]]) / np.linalg.norm(n0))


def test_cleaned_triangulates_concave_and_non_planar_faces_only():
    concave = [(0, 0, 0), (4, 0, 0), (4, 4, 0), (2, 1, 0), (0, 4, 0)]  # an arrow head (CCW, +Z normal)
    square = [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
    bent = [(0, 0, 2), (1, 0, 2), (1, 1, 2.5), (0, 1, 2)]
    positions = np.array(concave + square + bent, float)
    model = Model(positions, [(0, 1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12)],
                  [None, np.zeros((4, 2)), None], [0, 0, 1], [ModelMaterial("a"), ModelMaterial("b"),
                                                              ModelMaterial("unused")])
    result = cleaned(model)
    sizes = sorted(len(f) for f in result.faces)
    assert sizes == [3, 3, 3, 3, 3, 4]  # concave -> 3 triangles, square kept, bent quad -> 2
    assert [m.name for m in result.materials] == ["a", "b"]
    for face in result.faces:  # triangles keep the original facing
        points = result.positions[list(face)]
        normal = np.cross(points, np.roll(points, -1, 0)).sum(0)
        assert normal[2] > 0


def test_split_keeps_meshes_retail_sized():
    n = 300
    positions = np.random.default_rng(0).random((n * 3, 3))
    faces = [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(n)]
    model = Model(positions, faces, [None] * n, [0] * n, [ModelMaterial("m")])
    pieces = split(model, positions=100)
    assert sum(len(p.faces) for p in pieces) == n
    assert all(len(p.positions) <= 100 for p in pieces)
    first = pieces[1]
    assert np.allclose(first.positions[list(first.faces[0])], positions[[3 * 33, 3 * 33 + 1, 3 * 33 + 2]])
    assert [len(p.faces) for p in split(model, faces=128)] == [128, 128, 44]
    shared = Model(np.zeros((3, 3)) + np.arange(3)[:, None] * (1, 0, 0) + (0, 0, 1) * np.arange(3)[:, None] ** 2,
                   [(0, 1, 2)] * 10, [np.array([(i, 0), (i, 1), (i, 2)], float) for i in range(10)], [0] * 10, [ModelMaterial("m")])
    assert len(split(shared, uvs=6)) == 5  # 3 distinct UVs per face, so 2 faces per piece


def test_pack_model_is_lossless_and_pickle_free():
    model = scale_reference()
    model.materials[0].image = png()
    model.uvs[1] = np.array([(0, 1), (.5, .25), (1, 0), (0, 0)])
    data = pack_model(model)
    assert b"pickle" not in data
    again = unpack_model(data)
    assert again.faces == model.faces and again.face_materials == model.face_materials
    assert again.uvs[0] is None and np.allclose(again.uvs[1], model.uvs[1])
    assert np.allclose(again.positions, model.positions, atol=1e-5)
    assert again.materials[0].image == png() and again.materials[1].image is None


def test_unsupported_format_lists_what_works(tmp_path):
    (tmp_path / "a.3ds").write_bytes(b"MM")
    with pytest.raises(importers.ModelError, match=r"\.obj"):
        load_model(tmp_path / "a.3ds")


def test_look_alike_reference_matches_game_sizes():
    model = scale_reference()
    lo, hi = model.bounds()
    assert np.isclose(lo[1], 0) and np.isclose(hi[1], 1.5)       # pins 1.5 tall standing on 0
    assert np.isclose(hi[2], 3 + BALL_RADIUS)                     # ball at z = 3
    assert np.isclose(hi[0] - lo[0], 3 * 1.2 + 2 * .261, atol=.01)  # back row of four, 1.2 apart
    figures = scale_figures()
    assert np.isclose(figures.bounds()[1][1], 1.5)
    assert np.isclose(importers.UNITS["metres"] * .381, 1.5, atol=.01)  # a real pin (15 in) is 1.5 units


def test_flip_turns_faces_around_with_their_uvs():
    uv = np.array([(0, 0), (1, 0), (1, 1)], float)
    model = Model(np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0)], float), [(0, 1, 2)], [uv], [-1])
    flipped = oriented(model, ground=False, flip=True)
    assert flipped.faces == [(2, 1, 0)] and np.allclose(flipped.uvs[0], uv[::-1])
