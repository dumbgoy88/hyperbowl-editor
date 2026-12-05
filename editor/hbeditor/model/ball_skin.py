"""Ball skins: wrap one picture around the bowling ball.

The game's six player balls (common.dat, one per ball you can pick) use tiling textures whose UVs repeat 2-14
times. A skin gives each ball mesh fresh spherical UVs (equirectangular: u around the ball, v from top to
bottom) so the picture wraps around exactly `repeats` times, and stores the picture in each ball's own
texture (same size and mip count as the original, so the engine's limits stay untouched). The balls' emission
(a coloured glow the engine adds over the texture) is switched off so the picture keeps its colours.

The six meshes, materials and textures are used by nothing else in the game, so this changes only the ball.
common.dat is shared by every lane: once installed, the skin shows on every lane.
"""
from dataclasses import dataclass
from io import BytesIO
from math import pi

import numpy as np

BALL_NODES = ("ball/0", "ball_b_v1v1/0", "ball_e_v1v1/0", "ball_c/0", "ball_d/0", "ball_b/0")
POLE = .9995  # |dir.y| above this is a pole vertex: its u is undefined, so it takes its polygon's average


@dataclass(frozen=True)
class BallSkin:
    png: bytes
    repeats: int = 2  # 2: the whole picture faces you from any side; 1: one picture all the way round
    # Degrees around the ball from the finger holes, the side facing you while you aim: 0 puts the picture's
    # centre on the holes, 35 just beside them (fully in view while aiming).
    turn: float = 35.


def ball_meshes(common):
    """(node path, Mesh) for the six player balls."""
    from .native_nodes import find
    result = []
    for path in BALL_NODES:
        node = find(common, path)
        if node is None or node.mesh is None:
            raise KeyError(f"common.dat has no ball mesh at {path}")
        result.append((path, node.mesh))
    return result


def spherical_uvs(mesh, repeats: int, turn: float = 0.) -> tuple[np.ndarray, list[np.ndarray]]:
    """Per-corner (u, v) for a sphere-like mesh: (all uvs (n, 2), per-polygon uv index arrays).

    u grows around the vertical axis (`repeats` pictures per turn), v runs 0 at the top to 1 at the bottom (image
    row order). A picture's centre (u = .5) faces +z, the finger holes' side, turned by `turn` degrees. Polygons
    that straddle the seam get u shifted by `repeats` (textures repeat, so it stays continuous)."""
    positions = np.asarray(mesh.positions, np.float64)
    centre = (positions.min(0) + positions.max(0)) / 2
    uvs, indices = [], []
    for polygon in mesh.polygons:
        points = positions[polygon.corners["position"]] - centre
        lengths = np.linalg.norm(points, axis=1, keepdims=True)
        directions = points / np.where(lengths > 0, lengths, 1)
        angle = np.arctan2(directions[:, 0], directions[:, 2]) - np.radians(turn)
        u = (angle + pi) % (2 * pi) / (2 * pi) * repeats + .5 - repeats / 2  # the centre +z -> u = .5
        v = np.arccos(np.clip(directions[:, 1], -1, 1)) / pi
        pole = np.abs(directions[:, 1]) > POLE
        rest = ~pole
        if rest.any():
            if np.ptp(u[rest]) > repeats / 2:  # crosses the seam: unwrap the small side
                middle = (u[rest].min() + u[rest].max()) / 2
                u = np.where(rest & (u < middle), u + repeats, u)
            u = np.where(pole, u[rest].mean(), u)
        start = len(uvs)
        uvs.extend(zip(u, v))
        indices.append(np.arange(start, start + len(points)))
    return np.asarray(uvs, np.float32), indices


def fit_picture(png: bytes, width: int, height: int, aspect: float) -> "Image":
    """The picture at `width` x `height`, first padded with its own edge pixels to `aspect` (w / h) so the ball
    shows it undistorted at the equator."""
    from PIL import Image
    image = Image.open(BytesIO(png)).convert("RGBA")
    array = np.asarray(image)
    h, w = array.shape[:2]
    if w / h > aspect:  # too wide: extend top and bottom rows
        extra = round(w / aspect) - h
        array = np.pad(array, ((extra // 2, extra - extra // 2), (0, 0), (0, 0)), mode="edge")
    elif w / h < aspect:  # too tall: extend the left and right columns
        extra = round(h * aspect) - w
        array = np.pad(array, ((0, 0), (extra // 2, extra - extra // 2), (0, 0)), mode="edge")
    return Image.fromarray(array).resize((width, height), Image.Resampling.LANCZOS)


def skin_levels(skin: BallSkin, texture) -> list[np.ndarray]:
    from PIL import Image
    count = len(texture.mipmaps())
    # One repeat covers 1/repeats of the circumference (2πr / repeats) and the full height (πr).
    image = fit_picture(skin.png, texture.width, texture.height, 2 / skin.repeats)
    return [np.asarray(image.resize((max(1, texture.width >> level), max(1, texture.height >> level)),
                                    Image.Resampling.BOX), np.uint8).copy() for level in range(count)]


def skin_mesh(mesh, skin: BallSkin) -> None:
    """Give one ball mesh spherical UVs and the picture as its texture (in place)."""
    from hbtools.dat import Blob

    from .native_textures import image_texture
    uvs, indices = spherical_uvs(mesh, skin.repeats, skin.turn)
    mesh.quantized_uvs = Blob.from_quantized(uvs)
    mesh.uv_count = len(uvs)
    for polygon, index in zip(mesh.polygons, indices):
        corners = polygon.corners.copy()
        corners["uv"] = index
        polygon.corners = corners
    materials = {id(p.material): p.material for p in mesh.polygons if p.material is not None}
    for material in materials.values():
        # Each ball glows in its own colour (emission: purple, teal...), which the engine adds on top of the
        # texture. Turn it off so the picture shows in its true colours; the specular shine stays.
        colors = np.array(material.colors)
        colors[1, :3] = 0.
        material.colors = colors
    textures = {id(t): t for m in materials.values() if (t := image_texture(m)) is not None}
    for texture in textures.values():
        texture.replace_mipmaps(skin_levels(skin, texture))


def apply_ball_skin(common, skin: BallSkin) -> int:
    """Re-map the six ball meshes and replace their textures in `common` (in place). Returns meshes changed."""
    meshes = ball_meshes(common)
    for _, mesh in meshes:
        skin_mesh(mesh, skin)
    return len(meshes)


def preview_ball(common, skin: BallSkin | None, root: str = "ball_c"):
    """A detached copy of one ball with its finger holes and the skin applied (`common` is not changed).
    ball_c is the ball the game starts you with."""
    import copy

    from .native_nodes import clone_node, find
    twin = clone_node(find(common, root))
    sphere = twin.children[0]
    sphere.mesh = copy.deepcopy(sphere.mesh)
    if skin is not None:
        skin_mesh(sphere.mesh, skin)
    return twin
