"""Optional adapter for the original game's static DAT geometry."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from .meshes import EmptyMeshes, Mesh, MeshProvider, game_to_editor
from .native_nodes import applicable_roots, editable_nodes
from .native_scene import find_file

NODE_PREFIX = "node:"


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
    return NativeMeshes(pack, _triangulate, directory, scene_index)


class NativeMeshes:
    def __init__(self, pack, triangulate, directory: Path | None = None, scene: int = 0) -> None:
        self.pack = pack
        self.directory = directory
        self.placed: dict[str, str] = {}  # node name (casefolded) -> model root placed there by the scripts
        self._nodes_key = None
        self._nodes: dict = {}
        self.roots = {}
        if pack.common:
            self.roots.update((node.name.casefold(), node) for node in pack.common.roots)
        self.roots.update((node.name.casefold(), node) for node in pack.roots)
        self.triangulate = triangulate
        self.converted: dict[str, tuple[Mesh, ...]] = {}
        self.texture_edits: tuple = ()
        self.node_copies: tuple = ()
        self._added_copies: list = []
        self.removed_nodes: tuple = ()
        from .native_scene import PackSources
        self.sources = PackSources(directory, pack.common)
        if scene:
            self.sources.packs[scene] = pack
        self.material = lru_cache(maxsize=None)(self.surface)

    def surface(self, material):
        override = next((e for e in self.texture_edits if material is not None and e.material == material.name), None)
        if override is not None and material.name in self.owned_materials():
            from .native_textures import preview
            return preview(override.png, material), tuple(np.clip(material.colors[0, :3], 0, 1))
        return material_surface(material)

    def owned_materials(self) -> dict:
        if not hasattr(self, "_owned"):
            from .native_textures import level_materials
            self._owned = level_materials(self.pack)
        return self._owned

    def set_node_copies(self, copies: tuple, stage=None) -> bool:
        """Re-apply duplicated nodes to the in-memory pack. Returns True when caches were dropped."""
        if copies == self.node_copies:
            return False
        from .native_nodes import apply_copies, remove_copies
        remove_copies(self._added_copies)
        if stage is not None:
            self._stage_roots = tuple(applicable_roots(stage))
        self._added_copies = apply_copies(self.pack, copies, getattr(self, "_stage_roots", ()), self.sources)
        if hasattr(self, "_owned"):
            del self._owned  # primitives add no materials, but keep the cache honest
        self.node_copies = copies
        self._nodes_key = None
        for key in [k for k in self.converted if k.startswith(NODE_PREFIX)]:
            del self.converted[key]
        return True

    def set_texture_edits(self, edits: tuple) -> bool:
        """Returns True when cached meshes were dropped (the renderer must re-upload)."""
        if edits == self.texture_edits:
            return False
        self.texture_edits = edits
        self.converted.clear()
        self.material.cache_clear()
        return True

    def node_materials(self, key: str) -> list[tuple[str, object]]:
        """(material name, Material) for level-owned textured materials used under a node."""
        from .native_textures import materials_in
        entry = self._nodes.get(key)
        if not entry:
            return []
        owned = self.owned_materials()
        return [(name, owned[name]) for name in materials_in(entry[1]) if name in owned]

    def names(self) -> tuple[str, ...]:
        return tuple(root.name for root in self.roots.values())

    def node_items(self, stage, expanded=()) -> dict:
        """'node:<path>' -> NodeItem for every editable node of this stage's loaded level roots."""
        roots = tuple(applicable_roots(stage))
        key = (roots, tuple(sorted(expanded)))
        if key != self._nodes_key:
            self._nodes_key = key
            self._nodes = {NODE_PREFIX + path: entry
                           for path, entry in editable_nodes(self.pack, roots, expanded).items()}
            self.placed = placed_models(stage.text, self.common_script())
        return {key: entry[0] for key, entry in self._nodes.items()}

    def node_has_children(self, key: str) -> bool:
        entry = self._nodes.get(key)
        return bool(entry) and any(child is not None for child in entry[1].children)

    def node_roots(self) -> set[str]:
        return {entry[0].root.casefold() for entry in self._nodes.values()}

    def node_meshes(self, key: str) -> tuple[Mesh, ...]:
        item, node, parent_world = self._nodes[key]
        shift = np.identity(4)
        shift[:3, 3] = -np.asarray(item.pivot)
        batches = defaultdict(list)
        for mesh, matrix in geometry(node, shift @ parent_world):
            self.add_mesh(batches, mesh, matrix)
        if not batches:
            # Stand-ins: models the scripts place on nodes in this subtree (e.g. real_pin on each pin_N).
            own = shift @ parent_world @ np.asarray(node.matrix, np.float64)
            for spot, matrix in ((node, own), *walk_world(node, own)):
                model = self.roots.get(self.placed.get(spot.name.casefold(), ""))
                if model is not None:
                    for part in highest_lod(model):
                        # geometry(x, parent) applies x.matrix itself, so a LOD child's parent is spot @ model.
                        base = matrix if part is model else matrix @ np.asarray(model.matrix, np.float64)
                        for mesh, local in geometry(part, base):
                            self.add_mesh(batches, mesh, local)
        meshes = tuple(self.batch(material, parts) for material, parts in batches.items())
        return meshes or (MARKER,)

    def node_kind(self, key: str) -> str:
        """'light' (a real light node) or 'empty' for nodes with nothing to see in the game (drawn as a small orange
        cube), else ''."""
        meshes = self.meshes(key)
        if len(meshes) != 1 or meshes[0] is not MARKER:
            return ""
        node = self._nodes[key][1]
        # Only real light nodes count as lights. Classic's "reg-light"/"light-green" are empty points left from
        # the modelling file: the lane's lights come from RegAlley_Bowling.lgt (load_light/keep_light), not them.
        lights = [n for n in node.walk() if n.light_fields is not None or n.tag & 16]
        return "light" if lights else "empty"

    def common_script(self) -> str:
        if self.directory is None:
            return ""
        path = find_file(self.directory, "v5-commonscenes.enc")
        if path is None:
            return ""
        from .native_scene import decode
        return decode(path.read_bytes())

    def meshes(self, name: str) -> tuple[Mesh, ...]:
        if name.startswith(NODE_PREFIX):
            if name not in self.converted and name in self._nodes:
                self.converted[name] = self.node_meshes(name)
            return self.converted.get(name, ())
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


def placed_models(*scripts: str) -> dict[str, str]:
    """node name -> model root, via placement(name -> node) + object(name -> model index) + load(index -> file)."""
    placements, objects, classes, loads = {}, {}, {}, {}
    for text in scripts:
        for line in text.splitlines():
            tokens = line.split(";", 1)[0].split()
            if len(tokens) < 3:
                continue
            command = tokens[0].lower()
            try:
                if command == "placement" and len(tokens) >= 5:
                    placements[tokens[1].casefold()] = tokens[4].casefold()
                elif command == "object" and len(tokens) >= 4:
                    objects[tokens[1].casefold()] = int(tokens[3])
                    classes[tokens[1].casefold()] = tokens[2].casefold()
                elif command == "load" and len(tokens) >= 3:
                    loads.setdefault(int(tokens[2]), tokens[1].casefold())
            except ValueError:
                continue
    result = {}
    for name, node in placements.items():
        index = objects.get(name)
        if index is not None and index >= 0 and index in loads:
            result[node] = loads[index]
        elif index == -1 and classes.get(name) == "cbowlingball" and PLAYER_BALL in loads.values():
            result[node] = PLAYER_BALL  # the ball you pick at the start; ball_c is the game's first choice
    return result


PLAYER_BALL = "ball_c"


def highest_lod(model):
    """Only the *_high child of a model with *_high/_med/_low level-of-detail children; else the model."""
    children = [c for c in model.children if c is not None]
    high = [c for c in children if c.name.casefold().endswith("_high")]
    return high if high and any(c.name.casefold().endswith(("_med", "_low")) for c in children) else [model]


def walk_world(node, world: np.ndarray):
    """(node, world matrix) for node's descendants, child transforms applied (node itself is at `world`)."""
    for child in node.children:
        if child is not None:
            matrix = world @ np.asarray(child.matrix, np.float64)
            yield child, matrix
            yield from walk_world(child, matrix)


def marker_cube(half: float = .12) -> Mesh:
    """Pickable stand-in for nodes whose geometry lives elsewhere (e.g. the pin rack, pins in common.dat)."""
    corners = np.array([[x, y, z] for x in (-half, half) for y in (-half, half) for z in (-half, half)], np.float32)
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    positions, normals, indices = [], [], []
    for face in faces:
        quad = corners[list(face)]
        normal = np.cross(quad[1] - quad[0], quad[2] - quad[0])
        normal /= np.linalg.norm(normal)
        base = len(positions)
        positions.extend(quad)
        normals.extend([normal] * 4)
        indices.extend((base, base + 1, base + 2, base, base + 2, base + 3))
    return Mesh(np.asarray(positions, np.float32), np.asarray(indices, np.uint32),
                np.zeros((len(positions), 2), np.float32), np.asarray(normals, np.float32),
                None, (1., .55, .1))


MARKER = marker_cube()
