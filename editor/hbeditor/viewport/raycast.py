"""CPU ray casts against the viewport's instances (placing prefabs on surfaces, drop to floor)."""
import numpy as np

from .camera import transform


def world_triangles(document, items, exclude=frozenset()):
    """(instance id, (n, 3, 3) world-space triangles) for each instance with geometry."""
    for item in items:
        if item.id in exclude:
            continue
        matrix = transform(item)
        for mesh in document.provider.meshes(item.model):
            if not len(mesh.indices):
                continue
            points = mesh.positions @ matrix[:3, :3].T + matrix[:3, 3]
            yield item.id, points[np.asarray(mesh.indices).reshape(-1, 3)]


def intersect(origin, direction, triangles: np.ndarray) -> tuple[float, int] | None:
    """Nearest positive hit distance (in units of `direction`) and triangle index, Möller–Trumbore."""
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    e1, e2 = b - a, c - a
    p = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1. / det[ok]
    s = origin - a
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ direction) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6)
    if not hit.any():
        return None
    index = int(np.argmin(np.where(hit, t, np.inf)))
    return float(t[index]), index


def cast(document, items, origin, direction, exclude=frozenset()):
    """(hit point, instance id, face normal) of the nearest surface along the ray, or None."""
    origin = np.asarray(origin, np.float64)
    direction = np.asarray(direction, np.float64)
    best = None
    for key, triangles in world_triangles(document, items, exclude):
        found = intersect(origin, direction, triangles.astype(np.float64))
        if found and (best is None or found[0] < best[0]):
            best = (found[0], key, triangles[found[1]])
    if best is None:
        return None
    distance, key, triangle = best
    normal = np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0])
    length = np.linalg.norm(normal)
    normal = normal / length if length > 0 else np.array([0., 1., 0.])
    return origin + direction * distance, key, normal


def instance_bounds(document, item):
    """World-space (lo, hi) of an instance's meshes, or None."""
    matrix = transform(item)
    points = [mesh.positions @ matrix[:3, :3].T + matrix[:3, 3]
              for mesh in document.provider.meshes(item.model) if len(mesh.positions)]
    if not points:
        return None
    stacked = np.concatenate(points)
    return stacked.min(0), stacked.max(0)


def drop_offsets(document, items, keys) -> dict:
    """key -> (0, dy, 0) that lands each selected instance on the surface below it (or on y = 0)."""
    by_id = {item.id: item for item in items}
    offsets = {}
    for key in keys:
        item = by_id.get(key)
        bounds = item and instance_bounds(document, item)
        if bounds is None:
            continue
        lo, hi = bounds
        centre = (lo + hi) / 2
        floor = None
        # Probe the centre and the four bottom corners; rest on the highest surface below.
        for x, z in ((centre[0], centre[2]), (lo[0], lo[2]), (lo[0], hi[2]), (hi[0], lo[2]), (hi[0], hi[2])):
            hit = cast(document, items, (x, lo[1] + 1e-3, z), (0., -1., 0.), exclude=set(keys))
            if hit is not None and (floor is None or hit[0][1] > floor):
                floor = float(hit[0][1])
        if floor is None:
            floor = 0. if lo[1] > 0 else None
        if floor is not None and abs(floor - lo[1]) > 1e-6:
            offsets[key] = (0., floor - float(lo[1]), 0.)
    return offsets
