"""Editable .dat scene-graph nodes for native stages (verified in-game: test 2 in docs/progress/ingame.md).

An editable node is a direct child of a `load`ed root in the stage's levelN.dat (e.g. `towers_front`,
`a_pin_1_10`). The viewport shows it as an Instance whose pose is (pivot, 0 rotation, unit scale) when
unedited, where the pivot is the centre of its world-space bounding box. Its meshes are pivot-relative.

A NodeEdit stores the instance's absolute pose. Applying it to a pack:
    D  = transform(pose) @ T(-pivot)           # world-space delta
    L' = inverse(P) @ D @ P @ L                # P = parent world matrix, L = node local matrix
"""
from dataclasses import dataclass
from math import cos, radians, sin

import numpy as np

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class NodeEdit:
    path: str
    position: Vec3
    rotation: Vec3 = (0., 0., 0.)
    scale: Vec3 = (1., 1., 1.)


@dataclass(frozen=True)
class NodeItem:
    path: str          # "<root name>/<child index>", stable for a given pack
    label: str         # the node's own name
    root: str
    pivot: Vec3


def pose_matrix(position: Vec3, rotation: Vec3, scale: Vec3) -> np.ndarray:
    """Same convention as viewport.camera.transform: T @ Rz @ Ry @ Rx @ S."""
    x, y, z = map(radians, rotation)
    rx = np.array([[1, 0, 0], [0, cos(x), -sin(x)], [0, sin(x), cos(x)]])
    ry = np.array([[cos(y), 0, sin(y)], [0, 1, 0], [-sin(y), 0, cos(y)]])
    rz = np.array([[cos(z), -sin(z), 0], [sin(z), cos(z), 0], [0, 0, 1]])
    matrix = np.identity(4)
    matrix[:3, :3] = rz @ ry @ rx @ np.diag(scale)
    matrix[:3, 3] = position
    return matrix


def applicable_roots(stage) -> list[str]:
    """Root names drawn by the stage: `load` records that are static (-1) or placed in a scene."""
    names = []
    for record in stage.records:
        if record.command != "load" or len(record.tokens) < 4:
            continue
        try:
            index, scene = int(record.tokens[2]), int(record.tokens[3])
        except ValueError:
            continue
        if index == -1 or scene >= 0:
            names.append(record.tokens[1])
    return names


def editable_nodes(pack, root_names) -> dict[str, tuple]:
    """path -> (NodeItem, node, parent_world). Only level-pack roots are editable (common.dat is shared)."""
    wanted = {name.casefold() for name in root_names}
    result = {}
    for root in pack.roots:
        if root.name.casefold() not in wanted:
            continue
        parent_world = np.asarray(root.matrix, np.float64)
        for index, child in enumerate(root.children):
            if child is None:
                continue
            world = parent_world @ np.asarray(child.matrix, np.float64)
            bounds = subtree_bounds(child, world)
            # Groups like the pin rack hold no level geometry (pins come from common.dat) but must
            # stay editable: pivot at the node's world origin.
            centre = world[:3, 3] if bounds is None else (bounds[0] + bounds[1]) / 2
            pivot = tuple(float(v) for v in centre)
            item = NodeItem(f"{root.name}/{index}", child.name, root.name, pivot)
            result[item.path] = (item, child, parent_world)
    return result


def subtree_bounds(node, world: np.ndarray):
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)

    def visit(current, matrix):
        nonlocal lo, hi
        if current.mesh is not None and len(current.mesh.positions):
            points = np.asarray(current.mesh.positions, np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
            points = points[np.isfinite(points).all(1)]
            if len(points):
                lo, hi = np.minimum(lo, points.min(0)), np.maximum(hi, points.max(0))
        for child in current.children:
            if child is not None:
                visit(child, matrix @ np.asarray(child.matrix, np.float64))

    visit(node, world)
    return None if not np.isfinite(lo).all() else (lo, hi)


def is_default(item: NodeItem, edit: NodeEdit) -> bool:
    return (np.allclose(edit.position, item.pivot, atol=1e-6) and np.allclose(edit.rotation, 0, atol=1e-9)
            and np.allclose(edit.scale, 1, atol=1e-9))


def delta_matrix(item: NodeItem, edit: NodeEdit) -> np.ndarray:
    shift = np.identity(4)
    shift[:3, 3] = -np.asarray(item.pivot)
    return pose_matrix(edit.position, edit.rotation, edit.scale) @ shift


def apply_edits(pack, root_names, edits) -> int:
    """Rewrite edited nodes' local matrices in place. Returns the number of nodes changed."""
    nodes = editable_nodes(pack, root_names)
    changed = 0
    for edit in edits:
        if edit.path not in nodes:
            raise KeyError(f"Unknown node {edit.path!r}")
        item, node, parent_world = nodes[edit.path]
        if is_default(item, edit):
            continue
        local = np.asarray(node.matrix, np.float64)
        new = np.linalg.inv(parent_world) @ delta_matrix(item, edit) @ parent_world @ local
        node.matrices[0] = new.astype(node.matrices.dtype)
        changed += 1
    return changed
