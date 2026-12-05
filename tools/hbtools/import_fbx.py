"""Binary FBX (6.1 / 7.x, as written by Blender, Maya, 3ds Max, ...) -> `importers.Model`.

Reads mesh geometry, UVs, per-polygon materials (diffuse colour + texture, embedded or on disk) and the model
hierarchy's local transforms (translation, pre/post rotation, rotation, scaling, geometric offsets). Positions
are converted to metres from the file's UnitScaleFactor (centimetres by default), and the file's up axis is
reported as `Model.up`. ASCII FBX is not supported: re-export as binary or glTF.
"""
from __future__ import annotations

from pathlib import Path
import struct
import zlib

import numpy as np

from .importers import Builder, Model, ModelError, ModelMaterial, euler_xyz, flip_v, read_picture

MAGIC = b"Kaydara FBX Binary  \x00"
ARRAYS = {b"f": "<f4", b"d": "<f8", b"l": "<i8", b"i": "<i4", b"b": "u1"}
SCALARS = {b"Y": "<h", b"C": "?", b"I": "<i", b"F": "<f", b"D": "<d", b"L": "<q"}


class Node:
    __slots__ = ("name", "props", "children")

    def __init__(self, name: str, props: list, children: list) -> None:
        self.name, self.props, self.children = name, props, children

    def child(self, name: str):
        return next((c for c in self.children if c.name == name), None)

    def all(self, name: str):
        return [c for c in self.children if c.name == name]

    def value(self, name: str, default=None):
        node = self.child(name)
        return node.props[0] if node is not None and node.props else default


def parse(data: bytes) -> list[Node]:
    if not data.startswith(MAGIC):
        if data.lstrip().startswith((b";", b"FBXHeaderExtension")):
            raise ModelError("ASCII FBX isn't supported; export as binary FBX or glTF")
        raise ModelError("Not an FBX file")
    version = struct.unpack_from("<I", data, 23)[0]
    wide = version >= 7500
    head = struct.Struct("<QQQB" if wide else "<IIIB")

    def read(at: int):
        end, count, _, length = head.unpack_from(data, at)
        if end == 0:
            return None, at + head.size
        at += head.size
        name = data[at:at + length].decode("latin-1")
        at += length
        props = []
        for _ in range(count):
            code = data[at:at + 1]
            at += 1
            if code in SCALARS:
                fmt = struct.Struct(SCALARS[code])
                props.append(fmt.unpack_from(data, at)[0])
                at += fmt.size
            elif code in ARRAYS:
                n, encoding, size = struct.unpack_from("<III", data, at)
                at += 12
                raw = data[at:at + size]
                at += size
                if encoding == 1:
                    raw = zlib.decompress(raw)
                props.append(np.frombuffer(raw, ARRAYS[code], n))
            elif code in (b"S", b"R"):
                n = struct.unpack_from("<I", data, at)[0]
                raw = data[at + 4:at + 4 + n]
                at += 4 + n
                props.append(raw.decode("utf-8", "replace") if code == b"S" else raw)
            else:
                raise ModelError(f"Unknown FBX property type {code!r}")
        children = []
        while at < end:
            child, at = read(at)
            if child is None:
                break
            children.append(child)
        return Node(name, props, children), end

    nodes, at = [], 27
    while at < len(data) - head.size:
        node, at = read(at)
        if node is None:
            break
        nodes.append(node)
    return nodes


def properties(node: Node | None) -> dict:
    """Properties70 (7.x) / Properties60 (6.x) -> name: values."""
    result = {}
    if node is None:
        return result
    block = node.child("Properties70") or node.child("Properties60")
    if block is None:
        return result
    for p in block.children:
        if p.props:
            skip = 4 if block.name == "Properties70" else 3
            result[p.props[0]] = p.props[skip:]
    return result


def vector(props: dict, name: str, default) -> np.ndarray:
    values = props.get(name)
    return np.asarray(values[:3] if values and len(values) >= 3 else default, np.float64)


def local_matrix(props: dict) -> np.ndarray:
    matrix = np.identity(4)
    rotation = (euler_xyz(vector(props, "PreRotation", (0, 0, 0))) @ euler_xyz(vector(props, "Lcl Rotation", (0, 0, 0)))
                @ euler_xyz(vector(props, "PostRotation", (0, 0, 0))).T)
    matrix[:3, :3] = rotation * vector(props, "Lcl Scaling", (1, 1, 1))
    matrix[:3, 3] = vector(props, "Lcl Translation", (0, 0, 0))
    return matrix


def geometric_matrix(props: dict) -> np.ndarray:
    matrix = np.identity(4)
    matrix[:3, :3] = euler_xyz(vector(props, "GeometricRotation", (0, 0, 0))) * vector(props, "GeometricScaling",
                                                                                       (1, 1, 1))
    matrix[:3, 3] = vector(props, "GeometricTranslation", (0, 0, 0))
    return matrix


def layer(geometry: Node, name: str, values: str, indices: str):
    element = geometry.child(name)
    if element is None:
        return None
    mapping = element.value("MappingInformationType", "")
    reference = element.value("ReferenceInformationType", "Direct")
    data = element.value(values)
    if data is None:
        return None
    index = element.value(indices) if reference in ("IndexToDirect", "Index") else None
    return mapping, np.asarray(data), None if index is None else np.asarray(index, int)


def load_fbx(path: Path) -> Model:
    path = Path(path)
    top = {n.name: n for n in parse(path.read_bytes())}
    objects = top.get("Objects")
    if objects is None:
        raise ModelError("The FBX file has no objects")
    settings = properties(top.get("GlobalSettings"))
    unit = float((settings.get("UnitScaleFactor") or [1.0])[0]) / 100  # file unit in metres
    builder = Builder()
    if (settings.get("UpAxis") or [1])[0] == 2:
        builder.model.up = "Z"
    by_id = {}
    for node in objects.children:
        if node.props and isinstance(node.props[0], int):
            by_id[node.props[0]] = node
    parents: dict[int, list] = {}
    children: dict[int, list] = {}
    for c in (top.get("Connections").children if top.get("Connections") else []):
        if len(c.props) >= 3 and c.props[0] in ("OO", "OP"):
            child, parent = c.props[1], c.props[2]
            prop = c.props[3] if len(c.props) > 3 else ""
            parents.setdefault(child, []).append(parent)
            children.setdefault(parent, []).append((child, prop))

    def kind(node_id: int) -> str:
        node = by_id.get(node_id)
        return node.name if node is not None else ""

    materials: dict[int, int] = {}

    def material(material_id: int) -> int:
        if material_id in materials:
            return materials[material_id]
        node = by_id[material_id]
        props = properties(node)
        color = vector(props, "DiffuseColor", vector(props, "Diffuse", (.8, .8, .8)))
        factor = float((props.get("DiffuseFactor") or [1.])[0])
        if factor > 0:
            color = color * min(factor, 1.)
        alpha = 1 - float((props.get("TransparencyFactor") or [0.])[0])
        if "Opacity" in props:
            alpha = float(props["Opacity"][0])
        image = None
        for texture_id, prop in children.get(material_id, []):
            if kind(texture_id) != "Texture" or prop not in ("DiffuseColor", "Diffuse", "Maya|baseColor",
                                                             "base_color", ""):
                continue
            texture = by_id[texture_id]
            for video_id, _ in children.get(texture_id, []):
                if kind(video_id) == "Video":
                    content = by_id[video_id].value("Content")
                    if isinstance(content, bytes) and content:
                        image = content
            if image is None:
                reference = texture.value("RelativeFilename") or texture.value("FileName")
                if reference:
                    image = read_picture(path.parent, reference, builder.model.warnings)
            if image is not None:
                break
        name = str(node.props[1]).split("\x00", 1)[0] if len(node.props) > 1 else f"material{material_id}"
        materials[material_id] = builder.material(ModelMaterial(name or "material", (*np.clip(color, 0, 1), alpha),
                                                                image))
        return materials[material_id]

    for node_id, node in by_id.items():
        if node.name != "Geometry" or (len(node.props) > 2 and node.props[2] != "Mesh"):
            continue
        vertices = node.value("Vertices")
        loops = node.value("PolygonVertexIndex")
        if vertices is None or loops is None:
            continue
        positions = np.asarray(vertices, np.float64).reshape(-1, 3) * unit
        loops = np.asarray(loops, np.int64)
        ends = np.flatnonzero(loops < 0)
        corners = np.where(loops < 0, ~loops, loops)
        starts = np.concatenate([[0], ends[:-1] + 1])
        faces = [tuple(corners[s:e + 1].tolist()) for s, e in zip(starts, ends)]
        uv_layer = layer(node, "LayerElementUV", "UV", "UVIndex")
        uvs = None
        if uv_layer is not None:
            mapping, table, index = uv_layer
            table = flip_v(np.asarray(table, np.float64).reshape(-1, 2))
            if mapping == "ByPolygonVertex":
                per_corner = table[index] if index is not None else table
                uvs = [per_corner[s:e + 1] for s, e in zip(starts, ends)]
            elif mapping in ("ByVertice", "ByVertex", "ByControlPoint"):
                per_point = table[index] if index is not None else table
                uvs = [per_point[list(f)] for f in faces]
        model_ids = [p for p in parents.get(node_id, []) if kind(p) == "Model"]
        for model_id in model_ids or [None]:
            mats = [material(m) for m, _ in children.get(model_id, []) if kind(m) == "Material"] if model_id else []
            face_mats = [-1] * len(faces)
            mat_layer = node.child("LayerElementMaterial")
            if mats and mat_layer is not None:
                mapping = mat_layer.value("MappingInformationType", "AllSame")
                indices = np.asarray(mat_layer.value("Materials", [0]), int)
                if mapping == "AllSame" or len(indices) < len(faces):
                    face_mats = [mats[indices[0]] if 0 <= indices[0] < len(mats) else mats[0]] * len(faces)
                else:
                    face_mats = [mats[i] if 0 <= i < len(mats) else mats[0] for i in indices[:len(faces)]]
            elif mats:
                face_mats = [mats[0]] * len(faces)
                matrix = np.identity(4)
            if model_id is not None:
                matrix = world_matrix(model_id, by_id, parents, unit, kind)
            builder.add(positions, faces, uvs, face_mats, matrix)
    return builder.finish()


def world_matrix(model_id, by_id, parents, unit, kind) -> np.ndarray:
    """World matrix of a model with every translation converted to metres (rotations/scales unchanged)."""
    chain = []
    current = model_id
    while current is not None and len(chain) < 64:
        chain.append(current)
        current = next((p for p in parents.get(current, []) if kind(p) == "Model"), None)
    matrix = np.identity(4)
    for node_id in reversed(chain):
        local = local_matrix(properties(by_id[node_id]))
        local[:3, 3] *= unit
        matrix = matrix @ local
    geo = geometric_matrix(properties(by_id[model_id]))
    geo[:3, 3] *= unit
    return matrix @ geo
