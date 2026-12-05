"""COLLADA 1.4/1.5 (.dae, e.g. from SketchUp or older Blender) -> `importers.Model`.

Reads <triangles>/<polylist>/<polygons> geometry with TEXCOORD sets, node transforms (<matrix>, <translate>,
<rotate>, <scale>), <instance_geometry> material bindings and lambert/phong/blinn diffuse colour or texture.
Positions are converted to metres with <unit meter>; a Z_UP file sets `Model.up`.
"""
from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from .importers import Builder, Model, ModelError, ModelMaterial, flip_v, read_picture


def _strip(root: ET.Element) -> None:
    for element in root.iter():
        if isinstance(element.tag, str) and "}" in element.tag:
            element.tag = element.tag.split("}", 1)[1]


def _floats(text: str | None) -> np.ndarray:
    return np.array((text or "").split(), np.float64)


def _ints(text: str | None) -> np.ndarray:
    return np.array((text or "").split(), np.int64)


def _rotation(axis, degrees) -> np.ndarray:
    axis = np.asarray(axis, np.float64)
    axis = axis / (np.linalg.norm(axis) or 1)
    x, y, z = axis
    a = np.radians(degrees)
    c, s, t = np.cos(a), np.sin(a), 1 - np.cos(a)
    m = np.identity(4)
    m[:3, :3] = [[t * x * x + c, t * x * y - s * z, t * x * z + s * y],
                 [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
                 [t * x * z - s * y, t * y * z + s * x, t * z * z + c]]
    return m


def load_dae(path: Path) -> Model:
    path = Path(path)
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as error:
        raise ModelError(f"Not a readable COLLADA file: {error}") from error
    _strip(root)
    ids = {e.get("id"): e for e in root.iter() if e.get("id")}
    builder = Builder()
    unit = root.find("asset/unit")
    metre = float(unit.get("meter", 1)) if unit is not None else 1.0
    if (root.findtext("asset/up_axis") or "Y_UP").strip() == "Z_UP":
        builder.model.up = "Z"

    def ref(url: str | None):
        return ids.get((url or "").lstrip("#"))

    def source_array(source_id: str) -> tuple[np.ndarray, int]:
        source = ref(source_id)
        if source is None:
            raise ModelError(f"Missing COLLADA source {source_id}")
        if source.tag == "vertices":
            position = next((i for i in source.findall("input") if i.get("semantic") == "POSITION"), None)
            return source_array(position.get("source"))
        accessor = source.find("technique_common/accessor")
        stride = int(accessor.get("stride", 1)) if accessor is not None else 3
        return _floats(source.findtext("float_array")).reshape(-1, stride), stride

    images: dict[str, bytes | None] = {}

    def image(image_id: str) -> bytes | None:
        if image_id in images:
            return images[image_id]
        element = ids.get(image_id)
        reference = None
        if element is not None:
            reference = element.findtext("init_from") or element.findtext("init_from/ref")
        images[image_id] = read_picture(path.parent, reference, builder.model.warnings) if reference else None
        return images[image_id]

    materials: dict[str, int] = {}

    def material(material_id: str | None) -> int:
        if not material_id:
            return builder.default_material()
        if material_id in materials:
            return materials[material_id]
        element = ref(material_id) if material_id.startswith("#") else ids.get(material_id)
        color, picture = (.8, .8, .8, 1.), None
        effect = ref(element.find("instance_effect").get("url")) if element is not None and element.find(
            "instance_effect") is not None else None
        if effect is not None:
            params = {p.get("sid"): p for p in effect.iter("newparam")}
            diffuse = next((d for d in effect.iter("diffuse")), None)
            if diffuse is not None:
                if diffuse.find("color") is not None:
                    values = _floats(diffuse.findtext("color"))
                    color = tuple(values.tolist() + [1.] * (4 - len(values)))[:4]
                texture = diffuse.find("texture")
                if texture is not None:
                    target = texture.get("texture")
                    sampler = params.get(target)
                    if sampler is not None:
                        source = sampler.findtext(".//source")
                        surface = params.get(source) if source else None
                        target = (surface.findtext(".//init_from") if surface is not None
                                  else sampler.findtext(".//instance_image") or target)
                        instance = sampler.find(".//instance_image")
                        if instance is not None:
                            target = instance.get("url", "").lstrip("#")
                    picture = image(target)
                    if picture is not None:
                        color = (1., 1., 1., color[3])
            transparency = next((t for t in effect.iter("transparency")), None)
            if transparency is not None and transparency.findtext("float"):
                alpha = float(transparency.findtext("float"))
                if 0 <= alpha < 1:
                    color = (*color[:3], alpha) if alpha > 0 else color
        name = (element.get("name") or element.get("id")) if element is not None else material_id
        materials[material_id] = builder.material(ModelMaterial(name or "material", color, picture))
        return materials[material_id]

    def geometry(geometry_id: str, matrix: np.ndarray, bindings: dict[str, str]) -> None:
        element = ref(geometry_id)
        mesh = element.find("mesh") if element is not None else None
        if mesh is None:
            return
        for primitive in mesh:
            if primitive.tag not in ("triangles", "polylist", "polygons"):
                if primitive.tag in ("lines", "linestrips"):
                    builder.model.warnings.append("Skipped lines (only surfaces are imported)")
                continue
            inputs = primitive.findall("input")
            width = max(int(i.get("offset", 0)) for i in inputs) + 1
            position_input = next(i for i in inputs if i.get("semantic") == "VERTEX")
            positions, _ = source_array(position_input.get("source"))
            positions = positions[:, :3] * metre
            uv_input = next((i for i in inputs if i.get("semantic") == "TEXCOORD"
                             and i.get("set", "0") in ("0", "1")), None)
            uv_table = source_array(uv_input.get("source"))[0][:, :2] if uv_input is not None else None
            count = int(primitive.get("count", 0))
            if primitive.tag == "polygons":
                lists = [_ints(p.text) for p in primitive.findall("p")]
                sizes = [len(p) // width for p in lists]
                flat = np.concatenate(lists) if lists else np.zeros(0, np.int64)
            else:
                flat = _ints(primitive.findtext("p"))
                sizes = (_ints(primitive.findtext("vcount")).tolist() if primitive.tag == "polylist"
                         else [3] * count)
            flat = flat.reshape(-1, width)
            position_index = flat[:, int(position_input.get("offset", 0))]
            uv_index = flat[:, int(uv_input.get("offset", 0))] if uv_input is not None else None
            faces, uvs, at = [], [], 0
            for size in sizes:
                faces.append(tuple(position_index[at:at + size].tolist()))
                uvs.append(None if uv_table is None else flip_v(uv_table[uv_index[at:at + size]]))
                at += size
            symbol = primitive.get("material")
            target = material(bindings.get(symbol, symbol)) if symbol else builder.default_material()
            builder.add(positions, faces, uvs, [target] * len(faces), matrix)

    def node(element: ET.Element, parent: np.ndarray, depth: int = 0) -> None:
        if depth > 64:
            return
        local = np.identity(4)
        for child in element:
            values = _floats(child.text) if child.tag in ("matrix", "translate", "rotate", "scale") else None
            if child.tag == "matrix":
                step = values.reshape(4, 4).copy()
                step[:3, 3] *= metre
            elif child.tag == "translate":
                step = np.identity(4)
                step[:3, 3] = values[:3] * metre
            elif child.tag == "rotate":
                step = _rotation(values[:3], values[3])
            elif child.tag == "scale":
                step = np.diag([*values[:3], 1.])
            else:
                continue
            local = local @ step
        world = parent @ local
        for child in element:
            if child.tag in ("instance_geometry",):
                bindings = {b.get("symbol"): b.get("target", "") for b in child.iter("instance_material")}
                geometry(child.get("url"), world, bindings)
            elif child.tag == "instance_node":
                target = ref(child.get("url"))
                if target is not None:
                    node(target, world, depth + 1)
            elif child.tag == "node":
                node(child, world, depth + 1)

    scene = root.find("scene/instance_visual_scene")
    visual = ref(scene.get("url")) if scene is not None else root.find("library_visual_scenes/visual_scene")
    if visual is None:
        raise ModelError("The COLLADA file has no visual scene")
    for child in visual.findall("node"):
        node(child, np.identity(4))
    return builder.finish()
