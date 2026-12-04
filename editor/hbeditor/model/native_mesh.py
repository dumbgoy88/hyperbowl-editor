"""Optional adapter for the original game's static DAT geometry."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from .meshes import EmptyMeshes, Mesh, MeshProvider, game_to_editor
from .native_scene import find_file


def open_pack(directory: Path | None, scene_index: int) -> MeshProvider:
    if directory is None or not directory.is_dir():
        return EmptyMeshes("The project's original Data folder is unavailable.")
    try:
        from hbtools import dat
        from hbtools.export import _triangulate
    except ImportError as error:
        if error.name not in ("hbtools", "hbtools.dat", "hbtools.export"):
            raise
        return EmptyMeshes()
    level = find_file(directory, f"level{scene_index}.dat")
    common = find_file(directory, "common.dat")
    if level is None:
        return EmptyMeshes(f"level{scene_index}.dat is missing from the project's Data folder.")
    try:
        pack = dat.read_dat(level, common=common)
    except (dat.DatError, OSError) as error:
        return EmptyMeshes(str(error))
    return NativeMeshes(pack, _triangulate)


class NativeMeshes:
    def __init__(self, pack, triangulate) -> None:
        self.roots = {}
        if pack.common:
            self.roots.update((node.name.casefold(), node) for node in pack.common.roots)
        self.roots.update((node.name.casefold(), node) for node in pack.roots)
        self.triangulate = triangulate
        self.converted: dict[str, tuple[Mesh, ...]] = {}
        self.material = lru_cache(maxsize=None)(material_surface)

    def names(self) -> tuple[str, ...]:
        return tuple(root.name for root in self.roots.values())

    def meshes(self, name: str) -> tuple[Mesh, ...]:
        key = name.casefold()
        if key not in self.converted and key in self.roots:
            batches = defaultdict(list)
            for mesh, matrix in geometry(self.roots[key], np.eye(4)):
                self.add_mesh(batches, mesh, matrix)
            self.converted[key] = tuple(self.batch(material, parts) for material, parts in batches.items())
        return self.converted.get(key, ())

    def add_mesh(self, batches, source, matrix: np.ndarray) -> None:
        positions = source.positions @ matrix[:3, :3].T + matrix[:3, 3]
        normal_matrix = np.linalg.pinv(matrix[:3, :3]).T
        uvs, normals = source.uvs, source.normals
        for polygon in source.polygons:
            corners = polygon.corners
            loop = source.positions[corners["position"]]
            if len(loop) == 3:
                triangles = ((0, 1, 2),)
            else:
                triangles = self.triangulate(loop, polygon.normal)
            if not triangles:
                continue
            face_positions = positions[corners["position"]]
            face_uvs = np.zeros((len(corners), 2), np.float32)
            known = corners["uv"] < len(uvs)
            face_uvs[known] = uvs[corners["uv"][known]]
            face_normals = np.tile(polygon.normal, (len(corners), 1))
            known = corners["normal"] < len(normals)
            face_normals[known] = normals[corners["normal"][known]]
            face_normals = face_normals @ normal_matrix.T
            if all(np.isfinite(array).all() for array in (face_positions, face_normals, face_uvs)):
                batches[polygon.material].append(
                    (face_positions, face_normals, face_uvs, np.asarray(triangles, np.uint32).ravel())
                )

    def batch(self, material, polygons) -> Mesh:
        positions, normals, uvs = (
            np.concatenate(arrays, dtype=np.float32) for arrays in zip(*(part[:3] for part in polygons))
        )
        indices = []
        offset = 0
        for vertices, _, _, triangles in polygons:
            indices.append(triangles + offset)
            offset += len(vertices)
        texture, color = self.material(material)
        return Mesh(game_to_editor(positions), np.concatenate(indices), uvs, game_to_editor(normals),
                    texture, color)


def geometry(node, parent: np.ndarray):
    matrix = parent @ node.matrix
    if node.mesh is not None:
        yield node.mesh, matrix
    for child in node.children:
        if child is not None:
            yield from geometry(child, matrix)


def material_surface(material) -> tuple[np.ndarray | None, tuple[float, float, float]]:
    from hbtools.dat import DatError
    from hbtools.export import _image_for

    if material is None:
        return None, (.62, .66, .71)
    color = tuple(np.clip(material.colors[0, :3], 0, 1))
    image = _image_for(material)
    if image is not None:
        try:
            return image.mipmaps()[0], color
        except (DatError, IndexError):
            pass
    return None, color
