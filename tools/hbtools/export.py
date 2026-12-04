"""Export the DAT scene hierarchy and render meshes to glTF 2.0 binary."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import math
from pathlib import Path
import struct
import zlib

import numpy as np

from .dat import DatError, Material, Mesh, Node, Pack, Texture


@dataclass(slots=True)
class ExportSummary:
    nodes: int
    meshes: int
    triangles: int
    textures: int


def _png(pixels: np.ndarray) -> bytes:
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data)))

    height, width, _ = pixels.shape
    rows = b"".join(b"\x00" + row.tobytes() for row in pixels)
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _turn(a, b, c):
    ab = b - a
    ac = c - a
    return ab[0] * ac[1] - ab[1] * ac[0]


def _triangulate(positions, normal):
    """Orient the loop to its face normal and ear-clip simple planar n-gons."""
    if len(positions) < 3:
        return []
    coords = positions.astype(np.float64)
    newell = np.cross(coords, np.roll(coords, -1, axis=0)).sum(axis=0)
    if not np.any(newell):
        return []
    order = list(range(len(coords)))
    if np.dot(newell, normal) < 0:
        order.reverse()
        newell = -newell
    axis = int(np.argmax(np.abs(newell)))
    projection = coords[:, [(axis + 1) % 3, (axis + 2) % 3]]
    sign = np.sign(newell[axis])
    triangles = []
    while len(order) > 3:
        for i, middle in enumerate(order):
            left, right = order[i - 1], order[(i + 1) % len(order)]
            a, b, c = projection[[left, middle, right]]
            area = _turn(a, b, c) * sign
            if abs(area) <= 1e-12 and np.dot(b - a, b - c) <= 0:
                del order[i]
                break
            if area <= 0:
                continue
            if any(
                _turn(a, b, projection[j]) * sign >= 0 and
                _turn(b, c, projection[j]) * sign >= 0 and
                _turn(c, a, projection[j]) * sign >= 0
                for j in order if j not in (left, middle, right)
            ):
                continue
            triangles.append((left, middle, right))
            del order[i]
            break
        else:
            # A self-intersecting or non-planar legacy loop can defeat ear clipping.
            return triangles + [(order[0], order[i], order[i + 1]) for i in range(1, len(order) - 1)]
    if _turn(*projection[order]) * sign > 0:
        triangles.append(tuple(order))
    return triangles


def _rgba(argb):
    return np.column_stack([(argb >> shift) & 255 for shift in (16, 8, 0, 24)]).astype("u1")


def _normalize(vectors, fallback):
    lengths = np.linalg.norm(vectors, axis=1)
    invalid = (lengths <= 1e-10) | ~np.isfinite(lengths)
    vectors[~invalid] /= lengths[~invalid, None]
    vectors[invalid] = fallback
    return vectors


def _image_for(material):
    if material.texture is not None and material.texture.image is not None:
        return material.texture
    for slot in material.texture_slots:
        if slot is not None and slot.texture is not None and slot.texture.image is not None:
            return slot.texture
    return None


class _Glb:
    def __init__(self):
        self.document = {"asset": {"version": "2.0", "generator": "hbtools"}}
        self.binary = bytearray()
        self.images: dict[Texture, tuple[int, str]] = {}
        self.materials: dict[tuple[Material | None, bool], int] = {}
        self.meshes: dict[Mesh, int | None] = {}
        self.triangle_count = 0

    def append(self, section, entry):
        items = self.document.setdefault(section, [])
        items.append(entry)
        return len(items) - 1

    def view(self, data, *, target=None):
        self.binary.extend(bytes(-len(self.binary) % 4))
        view = {"buffer": 0, "byteOffset": len(self.binary), "byteLength": len(data)}
        if target is not None:
            view["target"] = target
        self.binary.extend(data)
        return self.append("bufferViews", view)

    def accessor(self, array, component_type, *, indices=False, normalized=False, bounds=False):
        vector_type = "SCALAR" if array.ndim == 1 else f"VEC{array.shape[1]}"
        accessor = {
            "bufferView": self.view(array.tobytes(), target=34963 if indices else 34962),
            "componentType": component_type,
            "count": len(array),
            "type": vector_type,
        }
        if bounds:
            accessor.update(min=array.min(axis=0).tolist(), max=array.max(axis=0).tolist())
        if normalized:
            accessor["normalized"] = True
        return self.append("accessors", accessor)

    def texture(self, texture, name):
        if texture in self.images:
            return self.images[texture]
        pixels = texture.mipmaps()[0]
        alpha = "OPAQUE"
        if texture.flags[0] and np.any(pixels[:, :, 3] != 255):
            alpha = "MASK" if np.all(np.isin(pixels[:, :, 3], [0, 255])) else "BLEND"
        image = self.append("images", {
            "bufferView": self.view(_png(pixels)), "mimeType": "image/png", "name": name,
        })
        index = self.append("textures", {"source": image, "name": name})
        self.images[texture] = index, alpha
        return index, alpha

    def material(self, material, vertex_alpha):
        key = material, vertex_alpha
        if key in self.materials:
            return self.materials[key]
        if material is None and not vertex_alpha:
            return None
        pbr = {"metallicFactor": 0.0, "roughnessFactor": 0.85}
        name = material.name if material is not None else "Vertex color"
        entry = {"name": name, "pbrMetallicRoughness": pbr, "doubleSided": True}
        alpha = "BLEND" if vertex_alpha else "OPAQUE"
        if material is not None:
            color = np.clip(material.diffuse, 0, 1).tolist()
            pbr["baseColorFactor"] = color
            pbr["roughnessFactor"] = math.sqrt(2.0 / (max(0.0, material.shininess) + 2.0))
            emission = np.clip(material.emission[:3], 0, 1)
            if np.any(emission):
                entry["emissiveFactor"] = emission.tolist()
            texture = _image_for(material)
            if texture is not None:
                texture_index, texture_alpha = self.texture(texture, name)
                pbr["baseColorTexture"] = {"index": texture_index}
                if alpha == "OPAQUE":
                    alpha = texture_alpha
                if "emissiveFactor" in entry:
                    entry["emissiveTexture"] = {"index": texture_index}
            if color[3] < 1:
                alpha = "BLEND"
        if alpha != "OPAQUE":
            entry["alphaMode"] = alpha
        index = self.append("materials", entry)
        self.materials[key] = index
        return index

    def mesh(self, mesh):
        if mesh in self.meshes:
            return self.meshes[mesh]
        batches = defaultdict(list)
        uv_table, normal_table = mesh.uvs, mesh.normals
        for polygon in mesh.polygons:
            corners = polygon.corners
            positions = mesh.positions[corners["position"]]
            triangles = _triangulate(positions, polygon.normal)
            if not triangles:
                continue
            uvs = np.zeros((len(corners), 2), dtype="<f4")
            known_uvs = corners["uv"] != 0xFFFF
            uvs[known_uvs] = uv_table[corners["uv"][known_uvs]]
            face_normal = _normalize(polygon.normal.reshape(1, 3).copy(), [0, 1, 0])[0]
            normals = np.tile(face_normal, (len(corners), 1))
            known_normals = corners["normal"] != 0xFFFF
            normals[known_normals] = normal_table[corners["normal"][known_normals]]
            _normalize(normals, face_normal)
            colors = _rgba(corners["argb"])
            batches[polygon.material].append((positions, normals, uvs, colors, triangles))

        primitives = []
        for material, polygons in batches.items():
            arrays = [np.concatenate(arrays) for arrays in zip(*(p[:4] for p in polygons))]
            positions, normals, uvs, colors = arrays
            if not all(np.isfinite(array).all() for array in arrays[:3]):
                raise DatError(f"Non-finite vertex attributes in {mesh.name!r}")
            offset = 0
            indices = []
            for poly_positions, _, _, _, triangles in polygons:
                indices.append(np.asarray(triangles, dtype="<u4").reshape(-1) + offset)
                offset += len(poly_positions)
            index_array = np.concatenate(indices)
            self.triangle_count += len(index_array) // 3
            # The maximum value of each index type is reserved for primitive restart.
            short_indices = index_array.max() < 65535
            if short_indices:
                index_array = index_array.astype("<u2")
            primitive = {
                "attributes": {
                    "POSITION": self.accessor(positions.astype("<f4", copy=False), 5126, bounds=True),
                    "NORMAL": self.accessor(normals.astype("<f4", copy=False), 5126),
                },
                "indices": self.accessor(index_array, 5123 if short_indices else 5125, indices=True),
            }
            if material is not None and _image_for(material) is not None:
                primitive["attributes"]["TEXCOORD_0"] = self.accessor(uvs, 5126)
            if np.any(colors != 255):
                primitive["attributes"]["COLOR_0"] = self.accessor(colors, 5121, normalized=True)
            material_index = self.material(material, bool(np.any(colors[:, 3] != 255)))
            if material_index is not None:
                primitive["material"] = material_index
            primitives.append(primitive)
        index = self.append("meshes", {"name": mesh.name, "primitives": primitives}) if primitives else None
        self.meshes[mesh] = index
        return index

    def node(self, node, matrix):
        entry = {"name": node.name}
        if not np.array_equal(matrix, np.eye(4)):
            entry["matrix"] = matrix.T.reshape(-1).tolist()
        index = self.append("nodes", entry)
        if node.mesh is not None:
            mesh = self.mesh(node.mesh)
            if mesh is not None:
                entry["mesh"] = mesh
        children = [self.node(child, child.matrix) for child in node.children if child is not None]
        if children:
            entry["children"] = children
        return index

    def bytes(self):
        if self.binary:
            self.binary.extend(bytes(-len(self.binary) % 4))
            self.document["buffers"] = [{"byteLength": len(self.binary)}]
        document = json.dumps(self.document, ensure_ascii=True, allow_nan=False,
                              separators=(",", ":")).encode("ascii")
        document += b" " * (-len(document) % 4)
        chunks = struct.pack("<I4s", len(document), b"JSON") + document
        if self.binary:
            chunks += struct.pack("<I4s", len(self.binary), b"BIN\0") + self.binary
        return struct.pack("<4sII", b"glTF", 2, len(chunks) + 12) + chunks


def _named_nodes(node: Node, name: str, parent_matrix: np.ndarray):
    world_matrix = parent_matrix @ node.matrix
    if node.name.casefold() == name:
        yield node, world_matrix
    for child in node.children:
        if child is not None:
            yield from _named_nodes(child, name, world_matrix)


def export_glb(pack: Pack, path: str | Path, *, object_name: str | None = None) -> ExportSummary:
    """Export every root, or one named subtree at its pack-space transform."""
    builder = _Glb()
    if object_name is None:
        selection = [(root, root.matrix) for root in pack.roots]
    else:
        selection = [match for root in pack.roots
                     for match in _named_nodes(root, object_name.casefold(), np.eye(4))]
        if not selection:
            raise DatError(f"No node named {object_name!r}")
        if len(selection) > 1:
            offsets = ", ".join(f"{node.offset:#x}" for node, _ in selection)
            raise DatError(f"Node name {object_name!r} is ambiguous at {offsets}")
    roots = [builder.node(root, matrix) for root, matrix in selection]
    scene = {"nodes": roots} if roots else {}
    builder.document.update(scene=0, scenes=[scene])
    Path(path).write_bytes(builder.bytes())
    return ExportSummary(
        len(builder.document.get("nodes", [])), len(builder.document.get("meshes", [])),
        builder.triangle_count, len(builder.images),
    )
