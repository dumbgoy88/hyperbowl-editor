"""Build brand-new game meshes and object nodes (model import, primitives).

Conventions (docs/format-dat.md, plus statistics over all 27,086 retail faces):
- Input faces are counter-clockwise when seen from outside (glTF/OBJ convention). The engine stores
  polygon loops clockwise against the stored face normal, so loops are reversed on write.
- UVs use the same top-left origin as glTF (the exporter passes them through unchanged).
- Face flags: 0 on 90% of retail faces. 1 appears mostly on rolling surfaces (walks, streets, lane
  wood, grass, gutters); meaning unverified, so new faces default to 0.
- Corner `reserved` is always 0, `argb` is 0xFFFFFFFF on 76% of corners (white, opaque).
- The polygon material-pointer slot is a stale runtime pointer the loader overwrites; any value works.
- Indices are u16: at most 65,535 positions / UVs / normals per mesh (split larger models).
"""
from __future__ import annotations

import copy

import numpy as np

from .dat import CORNER, Blob, DatError, Mesh, Node, NodeType, Polygon

TILE = 2.0  # world units per texture repeat on generated primitives
MAX_INDEX = 0xFFFE  # 0xFFFF means "absent" for UV/normal indices
LEGACY_POINTER = 0x01000000  # arbitrary non-zero, overwritten at load


def build_mesh(name: str, positions, faces, *, corner_uvs=None, corner_normals=None, materials=None,
               flags: int = 0, color: int = 0xFFFFFFFF) -> Mesh:
    """positions: (N,3). faces: sequence of index sequences (CCW, >= 3 corners).
    corner_uvs / corner_normals: per face, a (k,2)/(k,3) array matching that face's corners (or None).
    materials: per face Material or None."""
    positions = np.asarray(positions, dtype="<f4")
    if positions.ndim != 2 or positions.shape[1] != 3 or not np.isfinite(positions).all():
        raise DatError("positions must be a finite (N, 3) array")
    if len(positions) > MAX_INDEX:
        raise DatError(f"{len(positions)} positions exceed the engine's u16 limit; split the mesh")
    uv_table: dict[tuple, int] = {}
    normal_table: dict[tuple, int] = {}
    polygons = []
    for index, face in enumerate(faces):
        loop = [int(i) for i in face]
        if len(loop) < 3 or min(loop) < 0 or max(loop) >= len(positions):
            raise DatError(f"Face {index} has invalid corner indices")
        points = positions[loop].astype(np.float64)
        normal = _newell_normal(points)
        if normal is None:
            continue  # degenerate face
        uvs = None if corner_uvs is None or corner_uvs[index] is None else np.asarray(corner_uvs[index], "<f4")
        normals = None if corner_normals is None or corner_normals[index] is None else np.asarray(
            corner_normals[index], "<f4")
        order = list(range(len(loop)))[::-1]  # CCW in, clockwise against the normal on disk
        corners = np.zeros(len(loop), dtype=CORNER)
        for slot, k in enumerate(order):
            corners[slot]["position"] = loop[k]
            uv = (0.0, 0.0) if uvs is None else tuple(float(v) for v in uvs[k])
            corners[slot]["uv"] = uv_table.setdefault(_key(uv), len(uv_table))
            if normals is None:
                corners[slot]["normal"] = 0xFFFF
            else:
                n = tuple(float(v) for v in normals[k])
                corners[slot]["normal"] = normal_table.setdefault(_key(n), len(normal_table))
            corners[slot]["reserved"] = 0
            corners[slot]["argb"] = color
        if len(uv_table) > MAX_INDEX or len(normal_table) > MAX_INDEX:
            raise DatError("Too many distinct UVs/normals for one mesh; split the mesh")
        material = None if materials is None else materials[index]
        polygons.append(Polygon(normal.astype("<f4"), int(flags), float(np.dot(normal, points[0])),
                                LEGACY_POINTER, corners, material))
    uv_array = np.array(list(uv_table) or [(0.0, 0.0)], dtype="<f4").reshape(-1, 2)
    normal_array = np.array(list(normal_table), dtype="<f4").reshape(-1, 3)
    mesh = Mesh(2, name, positions, len(uv_array), len(normal_array), Blob.from_quantized(uv_array),
                Blob.from_quantized(normal_array), polygons, np.zeros((2, 3), "<f4"), 0.0)
    mesh.recompute_bounds()
    mesh.bounds = mesh.bounds.astype("<f4")
    return mesh


def transformed_mesh(mesh: Mesh, linear) -> Mesh:
    """A copy of `mesh` with the 3x3 `linear` (rotation/scale) applied to its positions, face normals, planes
    and vertex normals. Materials and UVs are shared with the original; a mirroring matrix flips the loops.

    Why: a ramp tilted by its node matrix let a fast ball sink into it in-game, the same ramp baked this way
    collides (in-game test 14). The exact engine cause is open: the GEOMETRY/BBOX paths use the mesh-local
    normal (exe 0x44A6F9), but the ball uses RADIUS, which reads the transformed one; and the loader turns
    node matrices into quaternions, so node scale (non-uniform) can't survive anyway. See
    docs/progress/collision-research.md, "Rotated nodes"."""
    linear = np.asarray(linear, np.float64)
    normal_matrix = np.linalg.inv(linear).T
    mirror = np.linalg.det(linear) < 0
    positions = (np.asarray(mesh.positions, np.float64) @ linear.T).astype("<f4")
    polygons = []
    for polygon in mesh.polygons:
        normal = normal_matrix @ np.asarray(polygon.normal, np.float64)
        length = np.linalg.norm(normal)
        normal = normal / length if length > 1e-12 else normal
        corners = polygon.corners[::-1].copy() if mirror else polygon.corners.copy()
        plane = float(np.dot(normal, positions[corners["position"][0]])) if len(corners) else polygon.plane
        polygons.append(Polygon(normal.astype("<f4"), polygon.flags, plane, polygon.legacy_pointer, corners,
                                polygon.material))
    normals = mesh.quantized_normals
    if mesh.normal_count:
        values = mesh.normals.astype(np.float64) @ normal_matrix.T
        lengths = np.linalg.norm(values, axis=1, keepdims=True)
        values = np.where(lengths > 1e-12, values / np.maximum(lengths, 1e-12), values)
        normals = Blob.from_quantized(values)
    twin = Mesh(mesh.stored_ref_count, mesh.name, positions, mesh.uv_count, mesh.normal_count,
                mesh.quantized_uvs, normals, polygons, np.zeros((2, 3), "<f4"), 0.0)
    twin.recompute_bounds()
    twin.bounds = twin.bounds.astype("<f4")
    return twin


def object_node(template: Node, name: str, mesh: Mesh, matrix=None) -> Node:
    """A new mesh node cloned from a retail mesh node (keeps its known-good flags/playback fields)."""
    if not template.tag & NodeType.OBJECT or template.mesh is None:
        raise DatError("Template must be a retail mesh node")
    node = copy.copy(template)
    node.name = name
    node.mesh = mesh
    node.children = []
    node.animation = None
    node.matrices = np.array(template.matrices)
    node.matrices[0] = np.identity(4, dtype=node.matrices.dtype) if matrix is None else matrix
    return node


def find_template(pack) -> Node:
    for node in pack.walk():
        if node.tag & NodeType.OBJECT and node.mesh is not None and node.animation is None:
            return node
    raise DatError("No retail mesh node to use as a template")


def box(size=(1.0, 1.0, 1.0), center=(0.0, 0.0, 0.0)):
    """Axis-aligned box: (positions, CCW quads, per-face corner UVs)."""
    sx, sy, sz = (np.asarray(size, float) / 2)
    cx, cy, cz = center
    p = np.array([[cx + x * sx, cy + y * sy, cz + z * sz]
                  for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    # index = 4*xi + 2*yi + zi; each face CCW seen from outside
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    uv = np.array([(0, 1), (1, 1), (1, 0), (0, 0)], float)
    uvs = []
    for a, b, _, d in faces:
        width = np.linalg.norm(p[b] - p[a])
        height = np.linalg.norm(p[d] - p[a])
        uvs.append(uv * (width, height) / TILE)
    return p, faces, uvs


def _newell_normal(points: np.ndarray):
    normal = np.zeros(3)
    for a, b in zip(points, np.roll(points, -1, axis=0)):
        normal += ((a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1]))
    length = np.linalg.norm(normal)
    return None if length < 1e-12 else normal / length


def _key(values) -> tuple:
    return tuple(round(v, 6) for v in values)


def ramp(size=(1.0, 1.0, 1.0), center=(0.0, 0.0, 0.0)):
    """Wedge rising along -Z (the bowling direction): low edge at +Z, high edge at -Z."""
    sx, sy, sz = np.asarray(size, float) / 2
    cx, cy, cz = center
    p = np.array([(-sx, -sy, sz), (sx, -sy, sz), (sx, -sy, -sz), (-sx, -sy, -sz),
                  (-sx, sy, -sz), (sx, sy, -sz)]) + (cx, cy, cz)
    faces = [(0, 3, 2, 1),            # bottom (faces -Y)
             (0, 1, 5, 4),            # slope
             (3, 4, 5, 2),            # back (faces -Z)
             (0, 4, 3), (1, 2, 5)]    # sides
    uvs = [np.array([(0, 0), (0, 1), (1, 1), (1, 0)], float), np.array([(0, 1), (1, 1), (1, 0), (0, 0)], float),
           np.array([(0, 1), (0, 0), (1, 0), (1, 1)], float), np.array([(0, 1), (1, 0), (1, 1)], float),
           np.array([(0, 1), (1, 1), (1, 0)], float)]
    width, height, depth = np.abs(size)
    spans = [(width, depth), (width, np.hypot(height, depth)), (width, height),
             (depth, height), (depth, height)]
    return p, faces, [uv * span / TILE for uv, span in zip(uvs, spans)]


def plane(size=(1.0, 1.0, 1.0), center=(0.0, 0.0, 0.0)):
    """Flat quad facing +Y (size.y ignored); one-sided like retail floors."""
    sx, _, sz = np.asarray(size, float) / 2
    cx, cy, cz = center
    p = np.array([(-sx, 0, sz), (sx, 0, sz), (sx, 0, -sz), (-sx, 0, -sz)]) + (cx, cy, cz)
    uv = np.array([(0, 1), (1, 1), (1, 0), (0, 0)], float)
    return p, [(0, 1, 2, 3)], [uv * np.abs([size[0], size[2]]) / TILE]


def cylinder(size=(1.0, 1.0, 1.0), center=(0.0, 0.0, 0.0), segments: int = 16):
    """Upright cylinder (Y axis), elliptical when size.x != size.z."""
    rx, hy, rz = np.asarray(size, float) / 2
    cx, cy, cz = center
    angles = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    ring = np.stack([np.cos(angles) * rx, np.zeros(segments), np.sin(angles) * rz], 1)
    p = np.concatenate([ring + (0, -hy, 0), ring + (0, hy, 0)]) + (cx, cy, cz)
    faces, uvs = [], []
    u0 = 0.0
    height = abs(size[1]) / TILE
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((i, i + segments, j + segments, j))  # CCW seen from outside
        u1 = u0 + np.linalg.norm(ring[j] - ring[i]) / TILE
        uvs.append(np.array([(u0, height), (u0, 0), (u1, 0), (u1, height)], float))
        u0 = u1
    # ring angles run +X -> +Z: clockwise seen from above (Y-up), so the top cap is reversed
    faces.append(tuple(reversed(range(segments, 2 * segments))))  # top (+Y)
    faces.append(tuple(range(segments)))                           # bottom (-Y)
    cap = np.stack([.5 + np.cos(angles) / 2, .5 + np.sin(angles) / 2], 1)
    cap *= np.abs([size[0], size[2]]) / TILE
    uvs += [cap[::-1], cap]
    return p, faces, uvs


PRIMITIVES = {"box": box, "ramp": ramp, "plane": plane, "cylinder": cylinder}
