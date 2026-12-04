"""Replace textures of level-owned materials (verified in-game: test 1 in docs/progress/ingame.md).

A TextureEdit names a material and carries PNG bytes. Applying it resizes the image to the original
texture's size and mip count (the engine's limits stay untouched) and stores it with the game's raw codec.
Materials that live in common.dat are shared by every stage and are not editable from a level.
"""
from dataclasses import dataclass
from io import BytesIO

import numpy as np


@dataclass(frozen=True)
class TextureEdit:
    material: str
    png: bytes


def image_texture(material):
    """The texture the game/preview shows for a material (same rule as hbtools.export._image_for)."""
    if material.texture is not None and material.texture.image is not None:
        return material.texture
    for slot in material.texture_slots:
        if slot is not None and slot.texture is not None and slot.texture.image is not None:
            return slot.texture
    return None


def level_materials(pack) -> dict[str, object]:
    """name -> Material for materials defined in this level pack (not inherited from common.dat)."""
    from hbtools.dat import Material

    inherited = {id(r) for r in pack.common.resources.values()} if pack.common else set()
    result = {}
    for resource in pack.resources.values():
        if isinstance(resource, Material) and id(resource) not in inherited and image_texture(resource):
            result.setdefault(resource.name, resource)
    return result


def materials_in(node) -> list[str]:
    names = []
    stack = [node]
    while stack:
        current = stack.pop()
        if current.mesh is not None:
            for polygon in current.mesh.polygons:
                if polygon.material is not None and polygon.material.name not in names:
                    names.append(polygon.material.name)
        stack.extend(c for c in current.children if c is not None)
    return names


def mip_chain(png: bytes, width: int, height: int, count: int) -> list[np.ndarray]:
    from PIL import Image

    image = Image.open(BytesIO(png)).convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    levels = []
    for level in range(count):
        size = (max(1, width >> level), max(1, height >> level))
        levels.append(np.asarray(image.resize(size, Image.Resampling.BOX), np.uint8).copy())
    return levels


def preview(png: bytes, material) -> np.ndarray:
    texture = image_texture(material)
    return mip_chain(png, texture.width, texture.height, 1)[0]


def apply_texture_edits(pack, edits) -> int:
    owned = level_materials(pack)
    changed = 0
    for edit in edits:
        material = owned.get(edit.material)
        if material is None:
            raise KeyError(f"Material {edit.material!r} is not editable in this level")
        texture = image_texture(material)
        count = len(texture.mipmaps())
        texture.replace_mipmaps(mip_chain(edit.png, texture.width, texture.height, count))
        changed += 1
    return changed
