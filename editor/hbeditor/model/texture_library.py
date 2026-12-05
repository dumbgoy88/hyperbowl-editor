"""Where textures come from for the texture picker: the game's own materials and the user's picture folders.

Game textures are read from the user's game files (never shipped). User folders: one Textures folder inside
the game install (created on first use) plus any folders added in the picker (remembered in QSettings).
"""
from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tga"}
SETTING = "textures/folders"
MAX_FILES = 5000


def default_folder() -> Path:
    """The unified Textures folder in the game install (~/Games/Hyperbowl/Textures by default)."""
    root = Path(os.environ.get("HB_GAME_ROOT") or Path.home() / "Games" / "Hyperbowl").expanduser()
    return root / "Textures"


@dataclass(frozen=True)
class GameTexture:
    scene: int          # 0 = common.dat, 1-6 = levels
    name: str           # material name
    width: int
    height: int


def game_materials(pack, scene: int) -> dict[str, object]:
    """name -> Material for textured materials owned by this pack (common.dat: all of its textured ones)."""
    from hbtools.dat import Material

    from .native_textures import image_texture, level_materials
    if scene != 0:
        return level_materials(pack)
    result = {}
    for resource in pack.resources.values():
        if isinstance(resource, Material) and image_texture(resource) is not None:
            result.setdefault(resource.name, resource)
    return result


def material_png(material) -> bytes:
    """A material's texture (largest mip) as PNG bytes."""
    from PIL import Image

    from .native_textures import image_texture
    pixels = image_texture(material).mipmaps()[0]
    out = BytesIO()
    Image.fromarray(pixels).save(out, "PNG")
    return out.getvalue()


def folder_images(folder: Path) -> list[Path]:
    """Image files in a folder and its subfolders, sorted by path (capped)."""
    found = []
    try:
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames.sort()
            for filename in sorted(filenames):
                if Path(filename).suffix.casefold() in IMAGE_SUFFIXES:
                    found.append(Path(dirpath) / filename)
                    if len(found) >= MAX_FILES:
                        return found
    except OSError:
        pass
    return found
