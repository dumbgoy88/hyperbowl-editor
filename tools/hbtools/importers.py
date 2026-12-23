"""Read 3D models made in other editors (Blender, SketchUp, Maya, ...) into one neutral `Model`.

Formats: Wavefront OBJ (+MTL), glTF 2.0 (.gltf/.glb), STL (ASCII/binary), PLY (ASCII/binary),
FBX (binary, 7.x; `import_fbx`) and COLLADA (.dae; `import_dae`). Only numpy and Pillow are needed.

Conventions of a `Model` (the same as the game and `hbtools.export`):
- positions as given by the file (the caller picks units and up axis with `oriented`), Y up;
- faces are counter-clockwise seen from their front;
- UVs have v pointing down (glTF/Direct3D): OBJ/PLY/FBX/DAE v is flipped on read.

Game scale: a pin is 1.5 units tall and pins stand 1.2 apart; real pins are 15 in tall, 12 in apart, so
1 game unit is about 10 inches (1 m = 3.94 units). See `UNITS` and `hbtools.reference`.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import io
import json
from pathlib import Path
import struct
import zlib
from urllib.parse import unquote

import numpy as np

METRE = 1 / 0.254  # game units per metre (1 unit = 10 in = 0.254 m)
UNITS = {  # file unit -> game units
    "game units": 1.0,
    "metres": METRE,
    "centimetres": METRE / 100,
    "millimetres": METRE / 1000,
    "inches": 0.1,
    "feet": 1.2,
}
FORMATS = {  # extension -> description (file dialogs)
    ".obj": "Wavefront OBJ", ".gltf": "glTF", ".glb": "glTF binary", ".fbx": "FBX", ".dae": "COLLADA",
    ".stl": "STL", ".ply": "PLY",
}


class ModelError(ValueError):
    """A model file that can't be read (bad or unsupported content)."""


@dataclass
class ModelMaterial:
    name: str
    color: tuple[float, float, float, float] = (.8, .8, .8, 1.)
    image: bytes | None = None  # encoded picture (PNG/JPEG/...), multiplied by `color`
    has_map: bool = field(default=False, compare=False, repr=False)  # the file named a picture (found or not)


@dataclass
class Model:
    positions: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    faces: list[tuple[int, ...]] = field(default_factory=list)
    uvs: list[np.ndarray | None] = field(default_factory=list)  # per face: (k, 2) or None
    face_materials: list[int] = field(default_factory=list)      # index into materials, -1 = none
    materials: list[ModelMaterial] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    up: str = "Y"  # up axis the file declares (FBX/COLLADA); a hint for `oriented`

    @property
    def triangles(self) -> int:
        return sum(len(f) - 2 for f in self.faces)

    def bounds(self) -> tuple[np.ndarray, np.ndarray] | None:
        used = self.used_positions()
        if not len(used):
            return None
        points = self.positions[used]
        return points.min(0), points.max(0)

    def used_positions(self) -> np.ndarray:
        if not self.faces:
            return np.zeros(0, int)
        return np.unique(np.concatenate([np.asarray(f, int) for f in self.faces]))


class Builder:
    """Collects meshes (with world transforms) and materials into one Model."""

    def __init__(self) -> None:
        self.model = Model()
        self._positions: list[np.ndarray] = []
        self._count = 0
        self._default = None

    def material(self, material: ModelMaterial) -> int:
        self.model.materials.append(material)
        return len(self.model.materials) - 1

    def default_material(self) -> int:
        if self._default is None:
            self._default = self.material(ModelMaterial("default"))
        return self._default

    def add(self, positions, faces, uvs=None, materials=None, matrix=None) -> None:
        """positions (N,3); faces: index tuples (CCW); uvs: per face (k,2) or None; materials: per face index."""
        positions = np.asarray(positions, np.float64).reshape(-1, 3)
        if matrix is not None:
            matrix = np.asarray(matrix, np.float64)
            positions = positions @ matrix[:3, :3].T + matrix[:3, 3]
            mirror = np.linalg.det(matrix[:3, :3]) < 0
        else:
            mirror = False
        base = self._count
        self._positions.append(positions)
        self._count += len(positions)
        for i, face in enumerate(faces):
            face = tuple(int(v) for v in face)
            if len(face) < 3 or min(face) < 0 or max(face) >= len(positions):
                continue
            uv = None if uvs is None or uvs[i] is None else np.asarray(uvs[i], np.float64).reshape(-1, 2)
            if mirror:
                face = face[::-1]
                uv = None if uv is None else uv[::-1]
            self.model.faces.append(tuple(base + v for v in face))
            self.model.uvs.append(uv)
            material = -1 if materials is None else int(materials[i] if np.ndim(materials) else materials)
            self.model.face_materials.append(self.default_material() if material < 0 else material)

    def finish(self) -> Model:
        self.model.positions = (np.concatenate(self._positions) if self._positions else np.zeros((0, 3)))
        if not np.isfinite(self.model.positions).all():
            raise ModelError("The model has non-finite vertex positions")
        if not self.model.faces:
            raise ModelError("The model has no polygons (points and lines can't be imported)")
        return self.model


# --------------------------------------------------------------------------------------------- helpers
def trs(translation=(0, 0, 0), rotation=(0, 0, 0, 1), scale=(1, 1, 1)) -> np.ndarray:
    """4x4 from translation, quaternion (x, y, z, w) and scale (glTF order T * R * S)."""
    x, y, z, w = (float(v) for v in rotation)
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.identity(4)
    m[:3, :3] = r * np.asarray(scale, np.float64)
    m[:3, 3] = translation
    return m


def euler_xyz(degrees) -> np.ndarray:
    """3x3 rotation applying X, then Y, then Z (FBX's default order, also COLLADA's usual stack)."""
    ax, ay, az = np.radians(np.asarray(degrees, np.float64))
    rx = np.array([[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]])
    ry = np.array([[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]])
    rz = np.array([[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]])
    return rz @ ry @ rx


def find_file(base: Path, reference: str) -> Path | None:
    """A texture path written by another tool: relative, absolute, Windows-style, or URL-escaped."""
    reference = unquote(reference.strip().strip('"'))
    if reference.startswith("file://"):
        reference = reference[7:]
    candidates = [Path(reference), base / reference]
    name = reference.replace("\\", "/").rsplit("/", 1)[-1]
    candidates += [base / reference.replace("\\", "/"), base / name]
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    # case-insensitive match next to the model (models made on Windows)
    try:
        lowered = name.casefold()
        return next((p for p in base.iterdir() if p.name.casefold() == lowered and p.is_file()), None)
    except OSError:
        return None


def read_picture(base: Path, reference: str, warnings: list[str]) -> bytes | None:
    path = find_file(base, reference)
    if path is None:
        warnings.append(f"Texture {reference!r} not found; using the material colour")
        return None
    return path.read_bytes()


def flip_v(uv: np.ndarray) -> np.ndarray:
    uv = np.array(uv, np.float64)
    uv[..., 1] = 1 - uv[..., 1]
    return uv


# --------------------------------------------------------------------------------------------- OBJ
def load_obj(path: Path) -> Model:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    vertices: list[list[float]] = []
    texcoords: list[list[float]] = []
    faces, face_uvs, face_materials = [], [], []
    names: dict[str, int] = {}
    libraries: list[str] = []
    builder = Builder()
    current = -1
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        keyword, _, rest = line.partition(" ")
        rest = rest.strip()
        if keyword == "v":
            values = rest.split()
            if len(values) < 3:
                raise ModelError(f"Bad vertex line: {raw!r}")
            vertices.append([float(v) for v in values[:3]])
        elif keyword == "vt":
            values = rest.split() + ["0"]
            texcoords.append([float(values[0]), float(values[1]) if len(values) > 2 else 0.])
        elif keyword == "f":
            corners = rest.split()
            loop, uv, ok = [], [], True
            for corner in corners:
                parts = corner.split("/")
                v = int(parts[0])
                loop.append(v - 1 if v > 0 else len(vertices) + v)
                if len(parts) > 1 and parts[1]:
                    t = int(parts[1])
                    uv.append(t - 1 if t > 0 else len(texcoords) + t)
                else:
                    ok = False
            if len(loop) < 3:
                continue
            faces.append(loop)
            face_uvs.append(uv if ok and uv else None)
            face_materials.append(current)
        elif keyword == "usemtl":
            if rest not in names:
                names[rest] = builder.material(ModelMaterial(rest))
            current = names[rest]
        elif keyword == "mtllib":
            libraries.append(rest)
    if not faces:
        raise ModelError("The OBJ file has no faces")
    materials = {}
    for library in libraries:
        found = find_file(path.parent, library) or _stand_in_library(path, names)
        if found is None:
            builder.model.warnings.append(f"Material library {library!r} not found")
            continue
        if found.name != Path(library.replace("\\", "/")).name:
            builder.model.warnings.append(f"Material library {library!r} not found; used {found.name}")
        materials.update(load_mtl(found, builder.model.warnings))
    for name, index in names.items():
        if name in materials:
            builder.model.materials[index] = materials[name]
    table = np.asarray(texcoords, np.float64).reshape(-1, 2)
    corners = [None if u is None or max(u) >= len(table) or min(u) < 0 else table[u] for u in face_uvs]
    for material in builder.model.materials:
        # TrenchBroom writes no map_Kd for a texture it couldn't load: find the picture by the material's name
        if material.image is None and not material.has_map:
            found = _picture_named(path.parent, material.name)
            if found is not None:
                material.image = found.read_bytes()
    _pixels_to_repeats(corners, face_materials, builder.model)
    uvs = [None if uv is None else flip_v(uv) for uv in corners]
    builder.add(np.asarray(vertices).reshape(-1, 3), faces, uvs, face_materials)
    return builder.finish()


def load_mtl(path: Path, warnings: list[str]) -> dict[str, ModelMaterial]:
    result: dict[str, ModelMaterial] = {}
    current = None
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.split("#", 1)[0].strip()
        keyword, _, rest = line.partition(" ")
        rest = rest.strip()
        if keyword == "newmtl":
            current = result.setdefault(rest, ModelMaterial(rest))
        elif current is None:
            continue
        elif keyword == "Kd":
            r, g, b = (float(v) for v in (rest.split() + ["0", "0"])[:3])
            current.color = (r, g, b, current.color[3])
        elif keyword in ("d", "Tr"):
            value = float(rest.split()[-1])
            current.color = (*current.color[:3], value if keyword == "d" else 1 - value)
        elif keyword == "map_Kd":
            words = rest.split()
            # options such as "-s 1 1 1" or "-bm 0.5" come first; the file name is what follows them
            i = 0
            arity = {"-s": 3, "-o": 3, "-t": 3, "-mm": 2, "-bm": 1, "-boost": 1, "-texres": 1, "-blendu": 1,
                     "-blendv": 1, "-clamp": 1, "-imfchan": 1, "-cc": 1}
            while i < len(words) and words[i].startswith("-") and words[i] in arity:
                i += 1 + arity[words[i]]
            reference = " ".join(words[i:])
            if reference:
                current.has_map = True
                current.image = read_picture(path.parent, reference, warnings)
    return result


PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".tga", ".bmp")


PIXEL_SPAN = 8  # median texture repeats per face above which UVs must be in pixels


def _pixels_to_repeats(corners: list, face_materials: list[int], model: Model) -> None:
    """TrenchBroom writes UVs in pixels (as if every picture were 1x1) when it couldn't load the textures, and the
    MTL beside such an OBJ may come from an older export. Normal UVs rarely repeat more than a few times per face
    (median at most ~7 in real maps); pixel UVs span 10-200+. Divide those by the picture's size."""
    spans: dict[int, list[float]] = {}
    for uv, material in zip(corners, face_materials):
        if uv is not None and material >= 0 and model.materials[material].image is not None:
            spans.setdefault(material, []).append(float(np.ptp(uv, axis=0).max()))
    if not spans:
        return
    whole = float(np.median([s for values in spans.values() for s in values]))
    rescaled = 0
    for material, values in spans.items():
        median = float(np.median(values))
        if not (median > PIXEL_SPAN or (whole > PIXEL_SPAN and median > 1)):
            continue
        size = _picture_size(model.materials[material].image)
        if size is None:
            continue
        for i, (uv, m) in enumerate(zip(corners, face_materials)):
            if m == material and uv is not None:
                corners[i] = uv / size
        rescaled += 1
    if rescaled:
        model.warnings.append(f"Texture coordinates were in pixels (TrenchBroom couldn't load the textures when "
                              f"exporting); scaled them to the picture size for {rescaled} material(s)")


def _picture_size(data: bytes) -> np.ndarray | None:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as picture:
            return np.array(picture.size, np.float64)
    except Exception:  # noqa: BLE001 - an unreadable picture keeps its UVs
        return None


def _stand_in_library(obj: Path, names: dict[str, int]) -> Path | None:
    """The OBJ's mtllib is gone (renamed or moved): use <obj name>.mtl, else an MTL next to it defining its materials."""
    try:
        libraries = sorted(p for p in obj.parent.iterdir() if p.suffix.casefold() == ".mtl" and p.is_file())
    except OSError:
        return None
    same = [p for p in libraries if p.stem.casefold() == obj.stem.casefold()]
    if same:
        return same[0]
    wanted = set(names)
    for library in libraries:
        try:
            text = library.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        defined = {line.split(None, 1)[1].strip() for line in text.splitlines()
                   if line.startswith("newmtl ") and len(line.split(None, 1)) > 1}
        if wanted and wanted <= defined:
            return library
    return None


def _picture_named(base: Path, material: str) -> Path | None:
    """A picture named after a material, e.g. 'qtex/Q1EX_026' → Q1EX_026.png beside the model or in a subfolder."""
    relative = material.replace("\\", "/").strip("/")
    stem = relative.rsplit("/", 1)[-1]
    if not stem:
        return None
    for folder in (base, base / "textures"):
        for suffix in PICTURE_SUFFIXES:
            for candidate in (folder / f"{relative}{suffix}", folder / f"{stem}{suffix}"):
                if candidate.is_file():
                    return candidate
    wanted = {f"{stem}{suffix}".casefold() for suffix in PICTURE_SUFFIXES}
    for root, depth in ((base, 0), (base, 1), (base, 2)):
        pattern = "/".join(["*"] * (depth + 1))
        try:
            found = next((p for p in sorted(root.glob(pattern)) if p.name.casefold() in wanted and p.is_file()), None)
        except OSError:
            found = None
        if found is not None:
            return found
    return None


# --------------------------------------------------------------------------------------------- STL
def load_stl(path: Path) -> Model:
    data = Path(path).read_bytes()
    binary = len(data) >= 84 and 84 + 50 * struct.unpack_from("<I", data, 80)[0] == len(data)
    if binary:
        count = struct.unpack_from("<I", data, 80)[0]
        records = np.frombuffer(data, np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")]),
                                count, 84)
        corners = records["v"].reshape(-1, 3).astype(np.float64)
    else:
        text = data.decode("latin-1")
        values = [line.split()[1:4] for line in text.splitlines() if line.strip().startswith("vertex")]
        corners = np.asarray(values, np.float64).reshape(-1, 3)
        if not len(corners) or len(corners) % 3:
            raise ModelError("The STL file has no complete triangles")
    positions, inverse = np.unique(corners, axis=0, return_inverse=True)  # weld shared corners
    faces = inverse.reshape(-1, 3)
    builder = Builder()
    builder.add(positions, [tuple(f) for f in faces if len(set(f)) == 3])
    return builder.finish()


# --------------------------------------------------------------------------------------------- PLY
PLY_TYPES = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2",
             "ushort": "u2", "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
             "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}


def load_ply(path: Path) -> Model:
    data = Path(path).read_bytes()
    end = data.find(b"end_header")
    if not data.startswith(b"ply") or end < 0:
        raise ModelError("Not a PLY file")
    header = data[:end].decode("latin-1").splitlines()
    body_start = data.index(b"\n", end) + 1
    fmt = "ascii"
    elements: list[tuple[str, int, list]] = []
    for line in header:
        words = line.split()
        if not words:
            continue
        if words[0] == "format":
            fmt = words[1]
        elif words[0] == "element":
            elements.append((words[1], int(words[2]), []))
        elif words[0] == "property" and elements:
            if words[1] == "list":
                elements[-1][2].append((words[4], PLY_TYPES[words[2]], PLY_TYPES[words[3]]))
            else:
                elements[-1][2].append((words[2], PLY_TYPES[words[1]], None))
    order = "<" if fmt == "binary_little_endian" else ">"
    tables: dict[str, dict[str, list]] = {}
    if fmt == "ascii":
        tokens = data[body_start:].decode("latin-1").split()
        at = 0
        for name, count, props in elements:
            columns = {p[0]: [] for p in props}
            for _ in range(count):
                for prop, kind, item in props:
                    if item is None:
                        columns[prop].append(float(tokens[at]))
                        at += 1
                    else:
                        n = int(float(tokens[at]))
                        columns[prop].append([int(float(t)) for t in tokens[at + 1:at + 1 + n]])
                        at += 1 + n
            tables[name] = columns
    else:
        at = body_start
        for name, count, props in elements:
            columns = {p[0]: [] for p in props}
            if all(item is None for _, _, item in props):  # fixed-size rows: one numpy read
                dtype = np.dtype([(p, order + kind) for p, kind, _ in props])
                rows = np.frombuffer(data, dtype, count, at)
                at += dtype.itemsize * count
                tables[name] = {p: rows[p] for p, _, _ in props}
                continue
            for _ in range(count):
                for prop, kind, item in props:
                    if item is None:
                        value = np.frombuffer(data, order + kind, 1, at)[0]
                        at += np.dtype(kind).itemsize
                        columns[prop].append(value)
                    else:
                        n = int(np.frombuffer(data, order + kind, 1, at)[0])
                        at += np.dtype(kind).itemsize
                        columns[prop].append(np.frombuffer(data, order + item, n, at).tolist())
                        at += np.dtype(item).itemsize * n
            tables[name] = columns
    vertex = tables.get("vertex")
    face = tables.get("face")
    if not vertex or not face:
        raise ModelError("The PLY file needs vertex and face elements")
    positions = np.column_stack([np.asarray(vertex[a], np.float64) for a in "xyz"])
    loops = face.get("vertex_indices") or face.get("vertex_index") or []
    uv = None
    for u, v in (("s", "t"), ("u", "v"), ("texture_u", "texture_v")):
        if u in vertex and v in vertex:
            uv = flip_v(np.column_stack([np.asarray(vertex[u], float), np.asarray(vertex[v], float)]))
    builder = Builder()
    model = builder.model
    if "red" in vertex:  # vertex colours: one material per (rounded) face colour
        colours = np.column_stack([np.asarray(vertex[c], float) for c in ("red", "green", "blue")])
        colours = colours / (255. if colours.max() > 1 else 1.)
        cache: dict[tuple, int] = {}
        mats = []
        for loop in loops:
            key = tuple(np.round(colours[list(loop)].mean(0) * 15) / 15)
            if key not in cache:
                cache[key] = builder.material(ModelMaterial(f"colour{len(cache) + 1}", (*key, 1.)))
            mats.append(cache[key])
    else:
        mats = None
    faces = [tuple(loop) for loop in loops]
    builder.add(positions, faces, None if uv is None else [uv[list(f)] for f in faces], mats)
    if len(model.materials) > 64:
        model.warnings.append(f"{len(model.materials)} vertex colours became materials; consider a texture")
    return builder.finish()


# --------------------------------------------------------------------------------------------- glTF
COMPONENTS = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
NORMALIZE = {5120: 127., 5121: 255., 5122: 32767., 5123: 65535.}


def load_gltf(path: Path) -> Model:
    path = Path(path)
    data = path.read_bytes()
    binary = None
    if data[:4] == b"glTF":
        _, _, length = struct.unpack_from("<4sII", data)
        at = 12
        document = None
        while at < min(length, len(data)):
            size, kind = struct.unpack_from("<I4s", data, at)
            chunk = data[at + 8:at + 8 + size]
            if kind == b"JSON":
                document = json.loads(chunk)
            elif kind == b"BIN\0":
                binary = chunk
            at += 8 + size
        if document is None:
            raise ModelError("The GLB file has no JSON chunk")
    else:
        document = json.loads(data.decode("utf-8"))
    return GltfReader(document, binary, path.parent).read()


class GltfReader:
    def __init__(self, document: dict, binary: bytes | None, base: Path) -> None:
        self.doc = document
        self.base = base
        required = set(document.get("extensionsRequired", []))
        unsupported = required - {"KHR_mesh_quantization", "KHR_texture_transform", "KHR_materials_unlit"}
        if unsupported:
            raise ModelError(f"Unsupported glTF extensions: {', '.join(sorted(unsupported))} "
                               "(export again without compression)")
        self.buffers = []
        for buffer in document.get("buffers", []):
            uri = buffer.get("uri")
            if uri is None:
                self.buffers.append(binary or b"")
            else:
                self.buffers.append(self.uri(uri))
        self.builder = Builder()
        self.materials: dict[int, int] = {}

    def uri(self, uri: str) -> bytes:
        if uri.startswith("data:"):
            return base64.b64decode(uri.split(",", 1)[1])
        found = find_file(self.base, uri)
        if found is None:
            raise ModelError(f"Missing file next to the model: {unquote(uri)}")
        return found.read_bytes()

    def view(self, index: int) -> tuple[bytes, int, int | None]:
        view = self.doc["bufferViews"][index]
        return self.buffers[view["buffer"]], view.get("byteOffset", 0), view.get("byteStride")

    def accessor(self, index: int) -> np.ndarray:
        accessor = self.doc["accessors"][index]
        dtype = np.dtype(COMPONENTS[accessor["componentType"]])
        width = WIDTHS[accessor["type"]]
        count = accessor["count"]
        if "bufferView" in accessor:
            buffer, offset, stride = self.view(accessor["bufferView"])
            offset += accessor.get("byteOffset", 0)
            item = dtype.itemsize * width
            stride = stride or item
            raw = np.frombuffer(buffer, np.uint8, (count - 1) * stride + item if count else 0, offset)
            rows = np.lib.stride_tricks.as_strided(raw, (count, item), (stride, 1)) if count else raw.reshape(0, item)
            values = np.ascontiguousarray(rows).view(dtype).reshape(count, width).astype(np.float64)
        else:
            values = np.zeros((count, width))
        sparse = accessor.get("sparse")
        if sparse:
            idx = sparse["indices"]
            buffer, offset, _ = self.view(idx["bufferView"])
            where = np.frombuffer(buffer, COMPONENTS[idx["componentType"]], sparse["count"],
                                  offset + idx.get("byteOffset", 0))
            val = sparse["values"]
            buffer, offset, _ = self.view(val["bufferView"])
            values[where.astype(int)] = np.frombuffer(buffer, dtype, sparse["count"] * width,
                                                      offset + val.get("byteOffset", 0)).reshape(-1, width)
        if accessor.get("normalized") and accessor["componentType"] in NORMALIZE:
            values = np.maximum(values / NORMALIZE[accessor["componentType"]], -1)
        return values if width > 1 else values[:, 0]

    def image(self, texture_info: dict | None) -> bytes | None:
        if not texture_info:
            return None
        texture = self.doc.get("textures", [])[texture_info["index"]]
        source = texture.get("source")
        for extension in texture.get("extensions", {}).values():
            source = extension.get("source", source) if source is None else source
        if source is None:
            return None
        image = self.doc["images"][source]
        if "bufferView" in image:
            buffer, offset, _ = self.view(image["bufferView"])
            return bytes(buffer[offset:offset + self.doc["bufferViews"][image["bufferView"]]["byteLength"]])
        try:
            return self.uri(image["uri"])
        except ModelError as error:
            self.builder.model.warnings.append(str(error))
            return None

    def material(self, index: int | None) -> tuple[int, int]:
        """(model material index, texcoord set)."""
        if index is None:
            return self.builder.default_material(), 0
        entry = self.doc["materials"][index]
        pbr = entry.get("pbrMetallicRoughness", {})
        info = pbr.get("baseColorTexture")
        color = pbr.get("baseColorFactor", [1, 1, 1, 1])
        gloss = entry.get("extensions", {}).get("KHR_materials_pbrSpecularGlossiness")
        if gloss:
            info, color = gloss.get("diffuseTexture", info), gloss.get("diffuseFactor", color)
        if index not in self.materials:
            self.materials[index] = self.builder.material(
                ModelMaterial(entry.get("name") or f"material{index}", tuple(float(c) for c in color),
                              self.image(info)))
        return self.materials[index], (info or {}).get("texCoord", 0)

    def read(self) -> Model:
        scenes = self.doc.get("scenes")
        if scenes:
            roots = scenes[self.doc.get("scene", 0)].get("nodes", [])
        else:
            children = {c for n in self.doc.get("nodes", []) for c in n.get("children", [])}
            roots = [i for i in range(len(self.doc.get("nodes", []))) if i not in children]
        for root in roots:
            self.node(root, np.identity(4))
        return self.builder.finish()

    def node(self, index: int, parent: np.ndarray) -> None:
        node = self.doc["nodes"][index]
        if "matrix" in node:
            local = np.asarray(node["matrix"], np.float64).reshape(4, 4).T
        else:
            local = trs(node.get("translation", (0, 0, 0)), node.get("rotation", (0, 0, 0, 1)),
                        node.get("scale", (1, 1, 1)))
        world = parent @ local
        if "mesh" in node:
            for primitive in self.doc["meshes"][node["mesh"]]["primitives"]:
                self.primitive(primitive, world)
        for child in node.get("children", []):
            self.node(child, world)

    def primitive(self, primitive: dict, world: np.ndarray) -> None:
        mode = primitive.get("mode", 4)
        if mode not in (4, 5, 6):
            self.builder.model.warnings.append("Skipped points/lines (only surfaces are imported)")
            return
        attributes = primitive["attributes"]
        if "POSITION" not in attributes:
            return
        positions = self.accessor(attributes["POSITION"])
        indices = (self.accessor(primitive["indices"]).astype(int) if "indices" in primitive
                   else np.arange(len(positions)))
        if mode == 5:
            triangles = [(indices[i], indices[i + 1], indices[i + 2]) if i % 2 == 0 else
                         (indices[i + 1], indices[i], indices[i + 2]) for i in range(len(indices) - 2)]
        elif mode == 6:
            triangles = [(indices[0], indices[i], indices[i + 1]) for i in range(1, len(indices) - 1)]
        else:
            triangles = indices[:len(indices) // 3 * 3].reshape(-1, 3)
        material, texcoord = self.material(primitive.get("material"))
        uv_key = f"TEXCOORD_{texcoord}"
        uv_table = self.accessor(attributes[uv_key]) if uv_key in attributes else None
        triangles = np.asarray(triangles, int).reshape(-1, 3)
        uvs = None if uv_table is None else [uv_table[t] for t in triangles]
        self.builder.add(positions, [tuple(t) for t in triangles], uvs, [material] * len(triangles), world)


# --------------------------------------------------------------------------------------------- dispatch
def load_model(path) -> Model:
    path = Path(path)
    suffix = path.suffix.casefold()
    try:
        if suffix == ".obj":
            return load_obj(path)
        if suffix in (".gltf", ".glb"):
            return load_gltf(path)
        if suffix == ".stl":
            return load_stl(path)
        if suffix == ".ply":
            return load_ply(path)
        if suffix == ".fbx":
            from .import_fbx import load_fbx
            return load_fbx(path)
        if suffix == ".dae":
            from .import_dae import load_dae
            return load_dae(path)
    except ModelError:
        raise
    except (KeyError, IndexError, ValueError, TypeError, struct.error, zlib.error) as error:
        raise ModelError(f"Couldn't read {path.name}: {error}") from error
    raise ModelError(f"Unsupported model format {suffix or path.name!r}; use one of "
                       + ", ".join(sorted(FORMATS)))


# --------------------------------------------------------------------------------------------- shaping
UP_AXES = ("Y", "Z")


def oriented(model: Model, *, scale: float = 1.0, up: str = "Y", ground: bool = True, flip: bool = False) -> Model:
    """A copy in game units, Y up, and (ground) with the bottom centre of its bounds at the origin.
    `flip` turns every face around (for models exported inside out: they look black in-game)."""
    positions = np.array(model.positions, np.float64)
    if up == "Z":  # Z-up right-handed (Blender, 3ds Max, SketchUp) -> Y-up: (x, y, z) -> (x, z, -y)
        positions = positions[:, [0, 2, 1]] * (1, 1, -1)
    elif up != "Y":
        raise ValueError(f"Unknown up axis {up!r}")
    positions *= float(scale)
    faces, uvs = list(model.faces), list(model.uvs)
    if flip:
        faces = [f[::-1] for f in faces]
        uvs = [None if uv is None else uv[::-1] for uv in uvs]
    result = Model(positions, faces, uvs, list(model.face_materials),
                   list(model.materials), list(model.warnings))
    if ground:
        bounds = result.bounds()
        if bounds is not None:
            lo, hi = bounds
            result.positions = positions - ((lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2)
    return result


def cleaned(model: Model, max_corners: int = 32) -> Model:
    """Triangulate polygons the game can't take as one face (non-planar, concave, or very large ones);
    drop unused materials. Planar convex polygons stay whole (fewer faces, same look)."""
    from .export import _triangulate

    faces, uvs, mats = [], [], []
    scale = 1.0
    bounds = model.bounds()
    if bounds is not None:
        scale = max(float(np.max(bounds[1] - bounds[0])), 1e-9)
    for face, uv, material in zip(model.faces, model.uvs, model.face_materials):
        if len(set(face)) < 3:
            continue
        if len(face) > 3:
            points = model.positions[list(face)]
            normal = np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0)
            length = np.linalg.norm(normal)
            if length < 1e-12:
                continue
            normal /= length
            planar = np.abs((points - points[0]) @ normal).max() <= 1e-4 * scale
            edges = np.roll(points, -1, axis=0) - points
            turns = np.cross(edges, np.roll(edges, -1, axis=0)) @ normal
            convex = (turns >= -1e-12 * scale * scale).all()
            if not (planar and convex and len(face) <= max_corners):
                for triangle in _triangulate(points, normal):
                    faces.append(tuple(face[i] for i in triangle))
                    uvs.append(None if uv is None else uv[list(triangle)])
                    mats.append(material)
                continue
        faces.append(tuple(face))
        uvs.append(uv)
        mats.append(material)
    used = sorted({m for m in mats if m >= 0})
    remap = {old: new for new, old in enumerate(used)}
    return Model(model.positions, faces, uvs, [remap.get(m, -1) for m in mats],
                 [model.materials[m] for m in used], list(model.warnings))


# Per-mesh sizes the game is known to handle: just under the largest retail meshes (level5 `flattened`: 1,636
# polygons; level4: 1,824 positions; level3: 5,121 UVs). In-game test 16: a 15,272-polygon fountain as ONE mesh
# drew screen-filling garbage and the ball fell through; the same model in 11 parts drew correctly and the ball
# rested on / collided with it. The engine's exact limit is unknown, so imports stay inside the retail range.
MESH_FACES = 1500
MESH_POSITIONS = 1800
MESH_UVS = 5000


def split(model: Model, faces: int = MESH_FACES, positions: int = MESH_POSITIONS, uvs: int = MESH_UVS) -> list[Model]:
    """Pieces no bigger than retail meshes (faces, positions and distinct UVs per mesh; see MESH_*)."""
    pieces: list[Model] = []
    current, remap, uv_keys = None, {}, set()
    for face, uv, material in zip(model.faces, model.uvs, model.face_materials):
        new = {v for v in face if v not in remap}
        keys = {(0., 0.)} if uv is None else {(round(float(a), 6), round(float(b), 6)) for a, b in uv}
        if (current is None or len(current.faces) >= faces or len(remap) + len(new) > positions
                or len(uv_keys | keys) > uvs):
            current, remap, uv_keys = Model(materials=model.materials), {}, set()
            current.positions = []
            pieces.append(current)
        uv_keys |= keys
        for v in face:
            if v not in remap:
                remap[v] = len(remap)
                current.positions.append(model.positions[v])
        current.faces.append(tuple(remap[v] for v in face))
        current.uvs.append(uv)
        current.face_materials.append(material)
    for piece in pieces:
        piece.positions = np.asarray(piece.positions, np.float64).reshape(-1, 3)
    return pieces


# --------------------------------------------------------------------------------------------- storage
def pack_model(model: Model) -> bytes:
    """Self-contained, lossless bytes for a project file (numpy .npz, no pickles)."""
    counts = np.array([len(f) for f in model.faces], np.uint32)
    flat = np.concatenate([np.asarray(f, np.uint32) for f in model.faces]) if model.faces else np.zeros(0, np.uint32)
    has_uv = np.array([uv is not None for uv in model.uvs], bool)
    uv_flat = np.concatenate([np.asarray(uv if uv is not None else np.zeros((len(f), 2)), np.float32).reshape(-1, 2)
                              for f, uv in zip(model.faces, model.uvs)]) if model.faces else np.zeros((0, 2))
    meta = {"version": 1, "materials": [{"name": m.name, "color": list(m.color)} for m in model.materials]}
    images = {f"image{i}": np.frombuffer(m.image, np.uint8) for i, m in enumerate(model.materials) if m.image}
    stream = io.BytesIO()
    np.savez_compressed(stream, meta=np.frombuffer(json.dumps(meta).encode(), np.uint8),
                        positions=np.asarray(model.positions, np.float32), counts=counts, corners=flat,
                        has_uv=has_uv, uvs=uv_flat.astype(np.float32),
                        materials=np.asarray(model.face_materials, np.int32), **images)
    return stream.getvalue()


def unpack_model(data: bytes) -> Model:
    with np.load(io.BytesIO(data), allow_pickle=False) as archive:
        meta = json.loads(archive["meta"].tobytes())
        if meta.get("version") != 1:
            raise ModelError("Unsupported stored model version")
        materials = [ModelMaterial(m["name"], tuple(m["color"]),
                                   archive[f"image{i}"].tobytes() if f"image{i}" in archive.files else None)
                     for i, m in enumerate(meta["materials"])]
        counts = archive["counts"].astype(int)
        ends = np.cumsum(counts)
        flat = archive["corners"].astype(int)
        uv_flat = archive["uvs"].astype(np.float64)
        has_uv = archive["has_uv"]
        faces, uvs = [], []
        for end, count, uv in zip(ends, counts, has_uv):
            faces.append(tuple(flat[end - count:end].tolist()))
            uvs.append(uv_flat[end - count:end] if uv else None)
        return Model(archive["positions"].astype(np.float64), faces, uvs, archive["materials"].tolist(), materials)


# --------------------------------------------------------------------------------------------- writers
def _png_bytes(image: bytes | None, color) -> tuple[bytes | None, bool]:
    """Re-encode a material picture as PNG (glTF/OBJ viewers all read PNG). Returns (png, has_alpha)."""
    if image is None:
        return None, color[3] < 1
    from PIL import Image
    picture = Image.open(io.BytesIO(image)).convert("RGBA")
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue(), picture.getextrema()[3][0] < 255


def write_glb(model: Model) -> bytes:
    """glTF binary (triangles, one primitive per material), readable by Blender and every modern tool."""
    from .export import _triangulate

    document = {"asset": {"version": "2.0", "generator": "hbtools importers"}, "scene": 0,
                "scenes": [{"nodes": [0]}], "nodes": [{"name": "model", "mesh": 0}]}
    binary = bytearray()

    def view(data: bytes, target=None) -> int:
        binary.extend(bytes(-len(binary) % 4))
        entry = {"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)}
        if target:
            entry["target"] = target
        binary.extend(data)
        document.setdefault("bufferViews", []).append(entry)
        return len(document["bufferViews"]) - 1

    def accessor(array: np.ndarray, component: int, kind: str, bounds=False, target=34962) -> int:
        entry = {"bufferView": view(array.tobytes(), target), "componentType": component, "count": len(array),
                 "type": kind}
        if bounds:
            entry.update(min=array.min(0).tolist(), max=array.max(0).tolist())
        document.setdefault("accessors", []).append(entry)
        return len(document["accessors"]) - 1

    groups: dict[int, list] = {}
    for face, uv, material in zip(model.faces, model.uvs, model.face_materials):
        groups.setdefault(material, []).append((face, uv))
    primitives = []
    for material, faces in groups.items():
        corners, uvs, indices = [], [], []
        for face, uv in faces:
            points = model.positions[list(face)]
            normal = np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0)
            if not np.any(normal):
                continue
            base = len(corners)
            corners.extend(points)
            uvs.extend(uv if uv is not None else np.zeros((len(face), 2)))
            indices.extend(base + i for triangle in _triangulate(points, normal) for i in triangle)
        if not indices:
            continue
        positions = np.asarray(corners, "<f4")
        primitive = {"attributes": {"POSITION": accessor(positions, 5126, "VEC3", True),
                                    "TEXCOORD_0": accessor(np.asarray(uvs, "<f4"), 5126, "VEC2")},
                     "indices": accessor(np.asarray(indices, "<u4"), 5125, "SCALAR", target=34963)}
        if material >= 0:
            primitive["material"] = material
        primitives.append(primitive)
    materials = []
    for m in model.materials:
        png, alpha = _png_bytes(m.image, m.color)
        pbr = {"baseColorFactor": [float(c) for c in m.color], "metallicFactor": 0., "roughnessFactor": .8}
        entry = {"name": m.name, "pbrMetallicRoughness": pbr}
        if png is not None:
            document.setdefault("images", []).append({"bufferView": view(png), "mimeType": "image/png",
                                                      "name": m.name})
            document.setdefault("textures", []).append({"source": len(document["images"]) - 1})
            pbr["baseColorTexture"] = {"index": len(document["textures"]) - 1}
        if alpha:
            entry["alphaMode"] = "BLEND"
        materials.append(entry)
    if materials:
        document["materials"] = materials
    document["meshes"] = [{"name": "model", "primitives": primitives}]
    binary.extend(bytes(-len(binary) % 4))
    document["buffers"] = [{"byteLength": len(binary)}]
    text = json.dumps(document, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    chunks = struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(binary), b"BIN\0") + binary
    return struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks


def write_obj(model: Model, path) -> list[Path]:
    """OBJ + MTL + PNG textures next to it. Returns every written file."""
    path = Path(path)
    stem = path.stem
    mtl = path.with_suffix(".mtl")
    written = [path, mtl]
    lines = [f"# {stem}: written by hbtools (1 unit = 1 HyperBowl game unit = 10 in)", f"mtllib {mtl.name}"]
    lines += [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z in model.positions]
    texcoords: dict[tuple, int] = {}
    face_lines = []
    current = None
    for face, uv, material in zip(model.faces, model.uvs, model.face_materials):
        if material != current:
            current = material
            face_lines.append(f"usemtl {_safe(model.materials[material].name) if material >= 0 else 'default'}")
        corners = []
        for k, v in enumerate(face):
            if uv is None:
                corners.append(f"{v + 1}")
                continue
            key = (round(float(uv[k][0]), 6), round(float(1 - uv[k][1]), 6))
            t = texcoords.setdefault(key, len(texcoords) + 1)
            corners.append(f"{v + 1}/{t}")
        face_lines.append("f " + " ".join(corners))
    lines += [f"vt {u:.6f} {v:.6f}" for u, v in texcoords]
    lines += face_lines
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    material_lines = []
    for i, m in enumerate(model.materials):
        name = _safe(m.name)
        material_lines += [f"newmtl {name}", "Kd {:.4f} {:.4f} {:.4f}".format(*m.color[:3]), f"d {m.color[3]:.4f}"]
        png, _ = _png_bytes(m.image, m.color)
        if png is not None:
            picture = path.with_name(f"{stem}_{name}.png")
            picture.write_bytes(png)
            written.append(picture)
            material_lines.append(f"map_Kd {picture.name}")
        material_lines.append("")
    mtl.write_text("\n".join(material_lines), encoding="utf-8")
    return written


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "_-." else "_" for ch in name) or "material"
