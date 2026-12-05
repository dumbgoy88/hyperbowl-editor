"""A bowling ball and a rack of ten pins in game units, to model against in other editors.

`scale_reference(common)` bakes the game's own meshes and textures (the player's ball `ball_c` and the
`real_pin` high LOD from common.dat); `scale_reference()` without a pack builds look-alikes of the same
size. Layout (Y up, bowling towards -Z, as in the lanes): pins stand on y = 0 with the head pin at the
origin and rows 1.2 units apart; the ball rests on y = 0 at z = +3.

Sizes: ball 0.774 across, pin 1.5 tall, so 1 game unit is about 10 in (see `importers.METRE`).
"""
from __future__ import annotations

import io

import numpy as np

from .importers import Builder, Model, ModelMaterial

PIN_SPACING = 1.2
PIN_BASE = 0.635      # real_pin mesh: origin above its base
BALL_RADIUS = 0.387
BALL_SPOT = (0., BALL_RADIUS, 3.)


def rack() -> list[tuple[float, float, float]]:
    """Ten pin spots: head pin at the origin, back row at -3 * 1.039."""
    row = PIN_SPACING * np.sqrt(3) / 2
    spots = []
    for r in range(4):
        for k in range(r + 1):
            spots.append(((k - r / 2) * PIN_SPACING, 0., -r * row))
    return spots


def _png(pixels: np.ndarray) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(pixels, np.uint8), "RGBA").save(out, "PNG")
    return out.getvalue()


def add_game_node(builder: Builder, node, matrix: np.ndarray, memo: dict) -> None:
    """Every mesh under `node` (a dat.Node), converted to Model faces (CCW, v down)."""
    from .export import _image_for

    world = matrix @ np.asarray(node.matrix, np.float64)
    mesh = node.mesh
    if mesh is not None and mesh.polygons:
        uv_table = mesh.uvs
        faces, uvs, mats = [], [], []
        for polygon in mesh.polygons:
            corners = polygon.corners[::-1]  # stored clockwise against the normal
            faces.append(tuple(int(i) for i in corners["position"]))
            known = corners["uv"] < len(uv_table)
            uv = np.zeros((len(corners), 2))
            uv[known] = uv_table[corners["uv"][known]]
            uvs.append(uv)
            material = polygon.material
            key = id(material)
            if key not in memo:
                if material is None:
                    memo[key] = builder.default_material()
                else:
                    texture = _image_for(material)
                    picture = _png(texture.mipmaps()[0]) if texture is not None else None
                    color = tuple(float(c) for c in np.clip(material.diffuse, 0, 1))
                    memo[key] = builder.material(ModelMaterial(material.name, (1., 1., 1., color[3])
                                                               if picture else color, picture))
            mats.append(memo[key])
        builder.add(np.asarray(mesh.positions, np.float64), faces, uvs, mats, world)
    for child in node.children:
        if child is not None and not child.name.casefold().endswith(("_med", "_low", "_collision")):
            add_game_node(builder, child, world, memo)


def scale_reference(common=None) -> Model:
    """Ball + ten pins. `common` = parsed common.dat (game meshes), or None for look-alikes."""
    builder = Builder()
    roots = {r.name.casefold(): r for r in common.roots} if common is not None else {}
    memo: dict = {}
    pin_root, ball_root = roots.get("real_pin"), roots.get("ball_c")
    for spot in rack():
        place = np.identity(4)
        place[:3, 3] = (spot[0], PIN_BASE, spot[2])
        if pin_root is not None:
            add_game_node(builder, pin_root, place, memo)
        else:
            _lathe_pin(builder, place, memo)
    place = np.identity(4)
    place[:3, 3] = BALL_SPOT
    if ball_root is not None:
        add_game_node(builder, ball_root, place, memo)
    else:
        _sphere(builder, place, memo)
    return builder.finish()


# ------------------------------------------------------------------------------------- look-alikes
PIN_PROFILE = [  # (height above the base, radius) in game units, base to top; 1.5 tall, 0.52 wide
    (0., .0), (0., .1), (.08, .15), (.3, .245), (.45, .261), (.62, .235), (.85, .14), (1.0, .092),
    (1.08, .095), (1.25, .125), (1.38, .115), (1.46, .07), (1.5, 0.)]


def _lathe_pin(builder: Builder, place: np.ndarray, memo: dict, segments: int = 16) -> None:
    if "pin_white" not in memo:
        memo["pin_white"] = builder.material(ModelMaterial("pin_white", (.95, .95, .93, 1.)))
        memo["pin_red"] = builder.material(ModelMaterial("pin_stripe", (.8, .1, .1, 1.)))
    angles = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    rings = [np.stack([np.cos(angles) * r, np.full(segments, h - PIN_BASE), -np.sin(angles) * r], 1)
             for h, r in PIN_PROFILE]
    positions = np.concatenate(rings)
    faces, mats = [], []
    for i in range(len(rings) - 1):
        height = PIN_PROFILE[i][0]
        stripe = 1.0 <= height < 1.08
        for k in range(segments):
            j = (k + 1) % segments
            a, b = i * segments + k, i * segments + j
            c, d = b + segments, a + segments
            faces.append((a, b, c, d))  # CCW from outside (angles run counter-clockwise seen from +Y)
            mats.append(memo["pin_red" if stripe else "pin_white"])
    builder.add(positions, faces, None, mats, place)


def _sphere(builder: Builder, place: np.ndarray, memo: dict, segments: int = 20, rings: int = 12) -> None:
    material = builder.material(ModelMaterial("ball", (.1, .15, .55, 1.)))
    positions = []
    for i in range(rings + 1):
        theta = np.pi * i / rings
        for k in range(segments):
            phi = 2 * np.pi * k / segments
            positions.append((np.sin(theta) * np.cos(phi), np.cos(theta), -np.sin(theta) * np.sin(phi)))
    positions = np.asarray(positions) * BALL_RADIUS
    faces = []
    for i in range(rings):
        for k in range(segments):
            j = (k + 1) % segments
            a, b = i * segments + k, i * segments + j
            c, d = b + segments, a + segments
            faces.append((a, d, c, b))
    builder.add(positions, faces, None, [material] * len(faces), place)


def scale_figures(common=None, gap: float = .25) -> Model:
    """One pin and the ball side by side (pin at the origin, ball to its +X), standing on y = 0: a compact
    yardstick to draw next to a model."""
    builder = Builder()
    roots = {r.name.casefold(): r for r in common.roots} if common is not None else {}
    memo: dict = {}
    place = np.identity(4)
    place[:3, 3] = (0., PIN_BASE, 0.)
    if "real_pin" in roots:
        add_game_node(builder, roots["real_pin"], place, memo)
    else:
        _lathe_pin(builder, place, memo)
    place = np.identity(4)
    place[:3, 3] = (.261 + gap + BALL_RADIUS, BALL_RADIUS, 0.)
    if "ball_c" in roots:
        add_game_node(builder, roots["ball_c"], place, memo)
    else:
        _sphere(builder, place, memo)
    return builder.finish()
