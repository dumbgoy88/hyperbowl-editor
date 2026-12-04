"""Procedural starter lane and reusable demo assets."""
from functools import cached_property
from math import cos, pi, sin

import numpy as np

from .meshes import Mesh, Vec3
from .stage import Stage


def entity_line(name: str, model: str, position: Vec3, kind: str = "Prop") -> str:
    xyz = " ".join(format(value, ".5g") for value in position)
    return f"entity {name} {model} {kind} {xyz}  0 0 0  1 1 1  1 1 1\n"


def template() -> Stage:
    text = "; Bowling Lane — starter template\ndeclare_scene 1\n\n"
    for index, asset in enumerate(("LaneDeck", "Gutter", "Backstop", "Ball", "Pin", "Block"), 1):
        text += f"load {asset} {index} -1 1 none -1 0\n"
    text += "\n"
    text += entity_line("Lane", "LaneDeck", (0, 0, 0), "Static")
    text += entity_line("Left_Gutter", "Gutter", (-1.40, 0, 0), "Static")
    text += entity_line("Right_Gutter", "Gutter", (1.40, 0, 0), "Static")
    text += entity_line("Backstop", "Backstop", (0, 0, -8.75), "Static")
    text += entity_line("Bowling_Ball", "Ball", (0.13, .24, 6), "Dynamic")
    number = 1
    for row in range(4):
        for column in range(row + 1):
            text += entity_line(f"Pin_{number:02d}", "Pin",
                                ((column - row / 2) * .40, 0, -5.6 - row * .37), "Dynamic")
            number += 1
    text += "\nload_light Key 1 1\nsound 0 pins.wav\n"
    return Stage.parse(text)


def mesh(positions, indices, uv, normals, texture=None, color=(1., 1., 1.)) -> Mesh:
    return Mesh(np.array(positions, np.float32), np.array(indices, np.uint32),
                np.array(uv, np.float32), np.array(normals, np.float32), texture, color)


def box(width: float, height: float, depth: float, color: Vec3, texture=None, *, top_at_origin=False) -> Mesh:
    x, y, z = width / 2, height, depth / 2
    a, b, c, d = (-x, 0, -z), (x, 0, -z), (x, 0, z), (-x, 0, z)
    e, f, g, h = (-x, y, -z), (x, y, -z), (x, y, z), (-x, y, z)
    faces = (((0, 1, 0), (e, f, g, h)), ((0, -1, 0), (d, c, b, a)),
             ((0, 0, -1), (a, b, f, e)), ((0, 0, 1), (c, d, h, g)),
             ((-1, 0, 0), (d, a, e, h)), ((1, 0, 0), (b, c, g, f)))
    positions, indices, uv, normals = [], [], [], []
    for normal, points in faces:
        start = len(positions)
        positions.extend((px, py - y if top_at_origin else py, pz) for px, py, pz in points)
        indices.extend(start + index for index in (0, 1, 2, 0, 2, 3))
        uv.extend(((0, 0), (1, 0), (1, 1), (0, 1)))
        normals.extend((normal,) * 4)
    return mesh(positions, indices, uv, normals, texture, color)


def turned(profile: list[tuple[float, float]], texture, color: Vec3) -> Mesh:
    sides = 24
    positions, indices, uv, normals = [], [], [], []
    for row, (y, radius) in enumerate(profile):
        low, high = profile[max(0, row - 1)], profile[min(len(profile) - 1, row + 1)]
        dy, dr = high[0] - low[0], high[1] - low[1]
        length = (dy * dy + dr * dr) ** .5
        for side in range(sides + 1):
            x, z = cos(2 * pi * side / sides), sin(2 * pi * side / sides)
            positions.append((radius * x, y, radius * z))
            normals.append((dy * x / length, -dr / length, dy * z / length))
            uv.append((side / sides, (y - profile[0][0]) / (profile[-1][0] - profile[0][0])))
            if row and side:
                a = row * (sides + 1) + side
                b = a - sides - 1
                indices.extend((b - 1, a - 1, a, b - 1, a, b))
    return mesh(positions, indices, uv, normals, texture, color)


def maple() -> np.ndarray:
    rng = np.random.default_rng(19)
    height, width = 1024, 256
    y, x = np.indices((height, width))
    boards = x // 8
    joints = (y + boards * 57) % 153
    shade = rng.normal(0, 1.1, (height, width)) + rng.uniform(-9, 9, 32)[boards]
    shade += 3 * np.sin(x * 4.1 + .28 * np.sin(y * .026)) - 15 * (x % 8 == 0) - 9 * (joints == 0)
    texture = np.clip(np.array([201, 151, 96]) + shade[..., None], 0, 255).astype(np.uint8)
    for row in (667, 810):
        for column in range(44, 215, 28):
            shape = (y >= row) & (y < row + 9) & (abs(x - column) <= (y - row) / 2)
            texture[shape] = (83, 57, 37)
    texture[842:847] = (106, 65, 42)
    return texture


def gutter() -> Mesh:
    xs = np.linspace(-.24, .24, 13)
    positions, uv, normals, indices = [], [], [], []
    for index, x in enumerate(xs):
        y = -.17 + .15 * (x / .24) ** 2
        normal = np.array((-2 * .15 * x / .24 ** 2, 1, 0))
        normal /= np.linalg.norm(normal)
        positions.extend(((x, y, -8.5), (x, y, 8.5)))
        uv.extend(((index / 12, 0), (index / 12, 1)))
        normals.extend((normal, normal))
        if index:
            p = 2 * index
            indices.extend((p - 2, p, p + 1, p - 2, p + 1, p - 1))
    return mesh(positions, indices, uv, normals, color=(.22, .29, .33))


class DemoMeshes:
    @cached_property
    def assets(self) -> dict[str, tuple[Mesh, ...]]:
        bands = np.full((128, 2, 3), (243, 232, 211), np.uint8)
        bands[78:85] = (210, 42, 48)
        bands[90:97] = (210, 42, 48)
        pins = turned([(0, .094), (.02, .109), (.09, .14), (.2, .151), (.33, .124),
                       (.43, .088), (.52, .058), (.59, .062), (.68, .078),
                       (.74, .06), (.77, .026), (.775, 0)], bands, (.96, .89, .8))
        ball_profile = [(-.24 * cos(pi * i / 24), .24 * sin(pi * i / 24))
                        for i in range(25)]
        y, x = np.indices((128, 128))
        wave = (np.sin(.17*x + .15*y + 1.5*np.sin(.08*y)) + 1) / 2
        ball_tex = (np.array([20, 67, 116]) + wave[..., None] * [39, 88, 93]).astype(np.uint8)
        return {
            "LaneDeck": (box(2.32, .17, 17, (.74, .50, .29), maple(), top_at_origin=True),),
            "Gutter": (gutter(),),
            "Backstop": (box(3.3, .65, .46, (.18, .25, .31)),),
            "Ball": (turned(ball_profile, ball_tex, (.12, .54, .76)),),
            "Pin": (pins,),
            "Block": (box(.72, .5, .72, (.41, .5, .58)),),
        }

    def names(self) -> tuple[str, ...]:
        return tuple(self.assets)

    def meshes(self, name: str) -> tuple[Mesh, ...]:
        return self.assets.get(name, ())
