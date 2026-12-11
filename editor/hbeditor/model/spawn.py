"""Centre-ray spawn advisory over the loaded level's collision geometry."""
from dataclasses import replace

import numpy as np

from ..viewport.raycast import intersect
from .native_nodes import applicable_roots, apply_solidity, clone_node, delta_matrix, own_solid
from .stage import Diagnostic


def mesh_drop(mesh, world, origin, triangulate):
    points = mesh.positions @ world[:3, :3].T + world[:3, 3]
    if not len(points):
        return None
    lo, hi = points.min(0), points.max(0)
    x, y, z = origin
    if not (lo[0] <= x <= hi[0] and lo[2] <= z <= hi[2] and lo[1] < y):
        return None
    triangles = []
    for face in mesh.polygons:
        indices = face.corners["position"]
        loop = points[indices]
        if (len(loop) < 3 or x < loop[:, 0].min() or x > loop[:, 0].max()
                or z < loop[:, 2].min() or z > loop[:, 2].max()):
            continue
        if len(loop) == 3:
            triangles.append(loop)
        else:
            triangles.extend(loop[list(t)] for t in triangulate(mesh.positions[indices], face.normal))
    if triangles:
        hit = intersect(origin, np.array([0., -1., 0.]), np.asarray(triangles))
        if hit:
            return hit[0]
    return None


def spawn_check(document):
    provider, project = document.provider, document.project
    pack = getattr(provider, "pack", None)
    if pack is None:
        return None
    roots = {name.casefold() for name in applicable_roots(project.stage)}
    if project.solidity:
        # The exporter changes flags in order. Share mesh data but keep the preview's flags intact.
        pack = replace(pack, records=[replace(r, node=clone_node(r.node)) for r in pack.records])
        apply_solidity(pack, project.solidity)
    items = {item.path: item for item in document.node_items().values()}
    deltas = {e.path: delta_matrix(items[e.path], e) for e in project.node_edits if e.path in items}
    surfaces = []
    origin = None

    def visit(node, path, parent, solid, removed):
        nonlocal origin
        world = parent @ node.matrix
        if path in deltas:
            world = deltas[path] @ world
        if node.name.casefold() == "real_ball":
            origin = world[:3, 3]
            return
        solid = solid and own_solid(node)
        removed = removed or path in project.removed_nodes
        if node.mesh is not None and not removed:
            surfaces.append((node, world, solid))
        for index, child in enumerate(node.children):
            if child is not None:
                visit(child, f"{path}/{index}", world, solid, removed)

    for root in pack.roots:
        if root.name.casefold() in roots:
            visit(root, root.name, np.eye(4), True, False)
    if origin is None:
        return None
    nearest = {}
    for node, world, solid in surfaces:
        distance = mesh_drop(node.mesh, world, origin, provider.triangulate)
        if distance is not None and (solid not in nearest or distance < nearest[solid][0]):
            nearest[solid] = distance, node.name
    solid, other = nearest.get(True), nearest.get(False)
    warning = solid is None or (other and other[0] < solid[0])
    details = []
    if other and warning:
        details.append(f"first surface {other[1]} is non-solid (approximately {other[0]:.2f} units below)")
    if solid:
        details.append(f"first solid surface {solid[1]} is approximately {solid[0]:.2f} units below")
    else:
        details.append("no solid surface below")
    return Diagnostic(0, "Ball start (centre ray): " + "; ".join(details), "warning" if warning else "info",
                      "real_ball")
