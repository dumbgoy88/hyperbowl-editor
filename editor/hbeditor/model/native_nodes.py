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
    # High Seas places real_ball inside the indexed rocking ship, which owns the lane.
    ball_parents = {r.tokens[3] for r in stage.records if r.command == "placement" and len(r.tokens) >= 5
                    and r.tokens[4].casefold() == "real_ball"}
    names = []
    for record in stage.records:
        if record.command != "load" or len(record.tokens) < 4:
            continue
        try:
            index, scene = int(record.tokens[2]), int(record.tokens[3])
        except ValueError:
            continue
        if index == -1 or scene >= 0 or record.tokens[2] in ball_parents:
            names.append(record.tokens[1])
    return names


def editable_nodes(pack, root_names, expanded=()) -> dict[str, tuple]:
    """path -> (NodeItem, node, parent_world). Only level-pack roots are editable (common.dat is shared).

    The editable frontier starts at the direct children of each loaded root. A path in `expanded` is
    replaced by its own children (paths "<root>/<i>/<j>..."). Pivots and parent matrices always come
    from the unedited pack; callers keep edits on disjoint subtrees (see Document.expand_node).
    """
    wanted = {name.casefold() for name in root_names}
    expanded = set(expanded)
    result = {}

    def visit(node, path, parent_world):
        world = parent_world @ np.asarray(node.matrix, np.float64)
        children = [(i, c) for i, c in enumerate(node.children) if c is not None]
        if path in expanded and children:
            for index, child in children:
                visit(child, f"{path}/{index}", world)
            return
        bounds = subtree_bounds(node, world)
        # Groups like the pin rack hold no level geometry (pins come from common.dat) but must
        # stay editable: pivot at the node's world origin.
        centre = world[:3, 3] if bounds is None else (bounds[0] + bounds[1]) / 2
        item = NodeItem(path, node.name, path.split("/", 1)[0], tuple(float(v) for v in centre))
        result[path] = (item, node, parent_world)

    for root in pack.roots:
        if root.name.casefold() not in wanted:
            continue
        root_world = np.asarray(root.matrix, np.float64)
        for index, child in enumerate(root.children):
            if child is not None:
                visit(child, f"{root.name}/{index}", root_world)
    return result


def has_children(pack, path: str) -> bool:
    node = find(pack, path)
    return node is not None and any(c is not None for c in node.children)


def find(pack, path: str):
    root_name, *indices = path.split("/")
    node = next((r for r in pack.roots if r.name == root_name), None)
    for index in indices:
        if node is None or int(index) >= len(node.children):
            return None
        node = node.children[int(index)]
    return node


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


def apply_edits(pack, root_names, edits, expanded=()) -> int:
    """Rewrite edited nodes' local matrices in place. Returns the number of nodes changed."""
    nodes = editable_nodes(pack, root_names, expanded)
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


# --- Duplicates (verified in-game: test 4, copies render and collide) ------------------------------

@dataclass(frozen=True)
class NodeCopy:
    """Deep copy of the node at `source`, appended to the source's parent. Meshes/materials are shared."""
    source: str
    name: str


def clone_node(node, name: str | None = None):
    import copy

    if node is None:
        return None
    twin = copy.copy(node)
    twin.matrices = np.array(node.matrices)
    twin.children = [clone_node(child) for child in node.children]
    if name is not None:
        twin.name = name
    return twin


def parent_of(pack, path: str):
    root_name, *indices = path.split("/")
    if not indices:
        return None
    return find(pack, "/".join([root_name, *indices[:-1]]))


@dataclass(frozen=True)
class NodePrimitive:
    """A generated shape (hbtools.build.PRIMITIVES) appended to a loaded level root. Verified in-game: test 7."""
    name: str
    kind: str                      # box | ramp | plane | cylinder
    size: Vec3 = (2., 2., 2.)
    position: Vec3 = (0., 1., 0.)  # node origin = shape centre
    material: str = ""             # level-owned material name ("" = first available)
    root: str = ""                 # level root to attach to ("" = first loaded root)
    # This shape's own picture (PNG bytes): put in a private copy of the material, so other shapes and the
    # lane keep theirs. None = the material's own texture.
    picture: bytes | None = None
    stretch: bool = False          # picture once per face (a poster) instead of repeating every TILE units


def own_material(material, name: str, png: bytes):
    """A private copy of `material` (and its texture) showing `png`, named after the shape it belongs to."""
    import copy

    from .native_textures import image_texture, mip_chain
    twin = copy.deepcopy(material)
    twin.name = f"{name}_picture"
    texture = image_texture(twin)
    texture.replace_mipmaps(mip_chain(png, texture.width, texture.height, len(texture.mipmaps())))
    return twin


def primitive_node(pack, entry: NodePrimitive, roots):
    from hbtools.build import PRIMITIVES, build_mesh, find_template, object_node
    from .native_textures import level_materials

    if entry.kind not in PRIMITIVES:
        raise KeyError(f"Unknown primitive {entry.kind!r}")
    wanted = (entry.root or (roots[0] if roots else "")).casefold()
    root = next((r for r in pack.roots if r.name.casefold() == wanted), None)
    if root is None:
        raise KeyError(f"No loaded level root {entry.root!r} for {entry.name}")
    materials = level_materials(pack)
    material = materials.get(entry.material) or next(iter(materials.values()), None)
    positions, faces, uvs = PRIMITIVES[entry.kind](entry.size, (0., 0., 0.))
    if entry.stretch:  # each face spans the texture once
        uvs = [np.asarray(uv, float) / np.where(np.abs(uv).max(0) > 0, np.abs(uv).max(0), 1) for uv in uvs]
    if entry.picture is not None and material is not None:
        material = own_material(material, entry.name, entry.picture)
    mesh = build_mesh(entry.name, positions, faces, corner_uvs=uvs, materials=[material] * len(faces))
    matrix = np.identity(4, dtype="<f4")
    matrix[:3, 3] = entry.position
    return root, object_node(find_template(pack), entry.name, mesh, matrix)


@dataclass(frozen=True)
class NodePrefab:
    """A model taken from any game pack (another stage's levelN.dat, or common.dat), placed in this stage.

    The source subtree is deep-copied with its meshes, materials and textures (common.dat resources stay
    shared). `position` is where the bottom centre of the model's bounds lands, in world space.
    """
    name: str
    scene: int                     # 0 = common.dat, 1-6 = levelN.dat
    source: str                    # node path in that pack ("<root>" or "<root>/<i>/...")
    position: Vec3 = (0., 0., 0.)
    root: str = ""                 # level root to attach to ("" = first loaded root)


def world_matrix(pack, path: str) -> np.ndarray:
    root_name, *indices = path.split("/")
    node = next(r for r in pack.roots if r.name == root_name)
    world = np.asarray(node.matrix, np.float64)
    for index in indices:
        node = node.children[int(index)]
        world = world @ np.asarray(node.matrix, np.float64)
    return world


def base_point(node, world: np.ndarray) -> np.ndarray:
    """Bottom centre of a subtree's world bounds (its origin when it has no geometry)."""
    bounds = subtree_bounds(node, world)
    if bounds is None:
        return np.asarray(world[:3, 3], np.float64)
    lo, hi = bounds
    return np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])


def target_root(pack, entry, roots):
    wanted = (entry.root or (roots[0] if roots else "")).casefold()
    root = next((r for r in pack.roots if r.name.casefold() == wanted), None)
    if root is None:
        raise KeyError(f"No loaded level root {entry.root!r} for {entry.name}")
    return root


def prefab_node(pack, entry: NodePrefab, roots, source, memo: dict):
    """(target root, new node) for a prefab. `source` is the pack holding entry.source."""
    import copy

    node = find(source, entry.source)
    if node is None:
        raise KeyError(f"Prefab source {entry.source!r} is missing from pack {entry.scene}")
    root = target_root(pack, entry, list(roots))
    world = world_matrix(source, entry.source)
    twin = clone_node(node)
    if source is not pack and source is not pack.common:
        # Foreign resources are copied once per source pack (memo), so repeated prefabs share them.
        # common.dat resources map to themselves: both packs were parsed with the same common Pack.
        if not memo and pack.common is not None:
            memo.update((id(r), r) for r in pack.common.resources.values())
        for current in twin.walk():
            if current.mesh is not None:
                current.mesh = copy.deepcopy(current.mesh, memo)
            if current.animation is not None:
                current.animation = copy.deepcopy(current.animation, memo)
            if current.playback is not None and current.playback.track is not None:
                current.playback = copy.copy(current.playback)
                current.playback.track = copy.deepcopy(current.playback.track, memo)
    twin.name = entry.name
    taken = {n.name.casefold() for n in pack.walk()}
    for child in twin.walk():
        if child is not twin and child.name.casefold() in taken:
            child.name = f"{entry.name}_{child.name}"[:60]
    shift = np.identity(4)
    shift[:3, 3] = np.asarray(entry.position, np.float64) - base_point(node, world)
    local = np.linalg.inv(np.asarray(root.matrix, np.float64)) @ shift @ world
    twin.matrices = np.array(twin.matrices)
    twin.matrices[0] = local.astype(twin.matrices.dtype)
    return root, twin


GLOW = .4


@dataclass(frozen=True)
class NodeImport:
    """A model made in another editor (OBJ, glTF, FBX, ...; `hbtools.importers`), placed in this stage.

    `model` holds `importers.pack_model` bytes of the model already in game units, Y up, with the bottom
    centre of its bounds at its origin; `position` is where that point lands (world space). Each of its
    materials becomes a copy of a level material showing the model's picture or colour (`imported_materials`).
    Models over the engine's u16 index limit become several mesh nodes: the first, with the others as children.
    """
    name: str
    model: bytes
    source: str = ""               # original file name, for Properties
    position: Vec3 = (0., 0., 0.)
    root: str = ""                 # level root to attach to ("" = first loaded root)
    # Self-lighting (material emission, 0-1). Lanes are lit from a few directions only, and a face turned away
    # from them renders black in-game (test 15); retail props carry emission for the same reason.
    glow: float = GLOW


def picture_png(material) -> bytes:
    """PNG of an imported material: its picture times its colour, or a flat swatch of the colour."""
    from io import BytesIO

    from PIL import Image
    color = np.clip(np.asarray(material.color, np.float64), 0, 1)
    if material.image is not None:
        try:
            image = Image.open(BytesIO(material.image)).convert("RGBA")
        except Exception:  # noqa: BLE001 - an unreadable picture keeps the colour
            image = None
        if image is not None:
            if np.any(color < 1):
                pixels = np.asarray(image, np.float64) * color
                image = Image.fromarray(np.clip(pixels + .5, 0, 255).astype(np.uint8), "RGBA")
            out = BytesIO()
            image.save(out, "PNG")
            return out.getvalue()
    out = BytesIO()
    Image.new("RGBA", (8, 8), tuple(int(round(c * 255)) for c in color)).save(out, "PNG")
    return out.getvalue()


def material_templates(pack) -> list:
    """Level-owned materials usable as templates, best first for a picture (square, large, typical lighting)."""
    from .native_textures import image_texture, level_materials
    candidates = []
    for material in level_materials(pack).values():
        texture = image_texture(material)
        count = texture.image.mip_count
        full = count in (0xFFFFFFFF, min(texture.width, texture.height).bit_length())
        candidates.append((material, texture, full))
    if not candidates:
        return []
    emissions = [round(float(np.mean(m.colors[1][:3])), 2) for m, t, _ in candidates if not t.flags[0]]
    typical = max(set(emissions), key=emissions.count) if emissions else 0.
    return sorted(candidates, key=lambda c: (abs(float(np.mean(c[0].colors[1][:3])) - typical),
                                             c[1].width != c[1].height, not c[2], -c[1].width * c[1].height))


def imported_materials(pack, stem: str, model, glow: float = 0.) -> list:
    """One game material per model material (copies of level templates; see `material_templates`)."""
    import copy
    from io import BytesIO

    from PIL import Image

    from .native_textures import image_texture, mip_chain
    templates = material_templates(pack)
    if not templates:
        raise KeyError("This level has no textured material to base imported materials on")
    taken = {r.name.casefold() for r in pack.resources.values() if hasattr(r, "name") and isinstance(r.name, str)}
    result = []
    for index, material in enumerate(model.materials):
        png = picture_png(material)
        alpha = Image.open(BytesIO(png)).getextrema()[3][0] < 250
        solid = material.image is None
        pool = [t for t in templates if bool(t[1].flags[0]) == alpha] or templates
        # pictures get the best (largest) texture; flat colours the smallest, they need no detail
        template = (min(pool, key=lambda t: t[1].width * t[1].height) if solid else pool[0])[0]
        twin = copy.deepcopy(template)
        safe = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "_-") else "_" for ch in material.name)
        name = f"{stem}_{safe}"[:48] or f"{stem}_{index}"
        n = 1
        while name.casefold() in taken:
            n += 1
            name = f"{stem}_{safe}"[:44] + f"_{n}"
        taken.add(name.casefold())
        twin.name = name
        twin.colors = np.array(twin.colors)
        twin.colors[0, :3] = 1.  # the picture carries the colour
        twin.colors[1, :3] = np.maximum(twin.colors[1, :3], float(np.clip(glow, 0, 1)))
        texture = image_texture(twin)
        texture.replace_mipmaps(mip_chain(png, texture.width, texture.height, len(texture.mipmaps())))
        result.append(twin)
    return result


def import_node(pack, entry: NodeImport, roots):
    """(target root, new node) for an imported model."""
    from hbtools.build import build_mesh, find_template, object_node
    from hbtools.importers import split, unpack_model

    root = target_root(pack, entry, list(roots))
    model = unpack_model(entry.model)
    materials = imported_materials(pack, entry.name, model, entry.glow)
    fallback = materials[0] if materials else None
    template = find_template(pack)
    nodes = []
    pieces = split(model)
    for i, piece in enumerate(pieces):
        name = entry.name if len(pieces) == 1 else f"{entry.name}_part{i + 1}"
        mesh = build_mesh(name, piece.positions, piece.faces, corner_uvs=piece.uvs,
                          materials=[materials[m] if m >= 0 else fallback for m in piece.face_materials])
        nodes.append(object_node(template, name, mesh))
    if not nodes:
        raise KeyError(f"{entry.name} has no polygons")
    if len(nodes) == 1:
        top = nodes[0]
    else:  # only groups may have children: the parts go under a copy of a retail group node
        import copy
        top = copy.copy(group_template(pack))
        top.name = entry.name
        top.children = nodes
        top.animation = None
    shift = np.identity(4)
    shift[:3, 3] = entry.position
    top.matrices = np.array(top.matrices)
    top.matrices[0] = (np.linalg.inv(np.asarray(root.matrix, np.float64)) @ shift).astype(top.matrices.dtype)
    return root, top


def group_template(pack):
    """A static, solid retail group node (no mesh, no animation) to hold several imported parts."""
    from hbtools.dat import NodeType
    for node in pack.walk():
        if (node.tag & NodeType.GROUP and not node.tag & (NodeType.OBJECT | NodeType.LIGHT)
                and node.animation is None and own_solid(node)):
            return node
    raise KeyError("This level has no group node to hold a large model's parts")


def apply_copies(pack, copies, roots=(), sources=None) -> list[tuple[object, object, str]]:
    """Append added nodes (copies, primitives, prefabs, imported models) in order. Returns (parent, node, new path) for undo.

    `sources(scene)` returns the pack for a prefab's source scene (parsed with this pack's common).
    """
    added = []
    memos: dict[int, dict] = {}
    for entry in copies:
        if isinstance(entry, NodePrefab):
            if entry.scene == 0:
                source = pack.common
            elif sources is None:
                raise KeyError(f"No pack source for prefab {entry.name!r}")
            else:
                source = sources(entry.scene)
            root, node = prefab_node(pack, entry, roots, source, memos.setdefault(entry.scene, {}))
            root.children.append(node)
            added.append((root, node, f"{root.name}/{len(root.children) - 1}"))
            continue
        if isinstance(entry, (NodePrimitive, NodeImport)):
            make = primitive_node if isinstance(entry, NodePrimitive) else import_node
            root, node = make(pack, entry, list(roots))
            root.children.append(node)
            added.append((root, node, f"{root.name}/{len(root.children) - 1}"))
            continue
        source = find(pack, entry.source)
        parent = parent_of(pack, entry.source)
        if source is None or parent is None:
            raise KeyError(f"Cannot copy missing node {entry.source!r}")
        twin = clone_node(source, entry.name)
        parent.children.append(twin)
        parent_path = entry.source.rsplit("/", 1)[0]
        added.append((parent, twin, f"{parent_path}/{len(parent.children) - 1}"))
    return added


def remove_copies(added) -> None:
    for parent, twin, _ in reversed(added):
        assert parent.children and parent.children[-1] is twin
        parent.children.pop()


def remap_after_delete(path: str, deleted: str) -> str | None:
    """Path of `path` once the sibling node at `deleted` is removed. None if it was inside `deleted`."""
    if path == deleted or path.startswith(deleted + "/"):
        return None
    parent, index = deleted.rsplit("/", 1)
    prefix = parent + "/"
    if not path.startswith(prefix):
        return path
    head, _, rest = path[len(prefix):].partition("/")
    if not head.isdigit() or int(head) <= int(index):
        return path
    return prefix + str(int(head) - 1) + ("/" + rest if rest else "")


# --- Removed geometry (original nodes keep their names, so scripts still find them) -------------------

def remove_geometry(pack, paths) -> list[tuple[object, object]]:
    """Strip meshes from the subtrees at `paths`. Returns (node, mesh) pairs so callers can put them back."""
    stripped = []
    for path in paths:
        node = find(pack, path)
        if node is None:
            raise KeyError(f"Unknown node {path!r}")
        for current in node.walk():
            if current.mesh is not None:
                stripped.append((current, current.mesh))
                current.mesh = None
    return stripped


SOLID = 0x01  # bit 0 of Node.flags_after[1]: the node's triangles enter the stage's collision octree


def own_solid(node) -> bool:
    return bool(node.flags_after[1] & SOLID)


def set_own_solid(node, solid: bool) -> None:
    flags = node.flags_after
    node.flags_after = flags[:1] + bytes([(flags[1] & ~SOLID & 0xFF) | (SOLID if solid else 0)]) + flags[2:]


def is_solid(pack, path: str) -> bool:
    """Whether the ball can hit the node at `path`: its own bit and every group above it must be set (a cleared
    group prunes its whole subtree; docs/progress/collision-research.md)."""
    root_name, *indices = path.split("/")
    node = next((r for r in pack.roots if r.name == root_name), None)
    chain = [node]
    for index in indices:
        node = node.children[int(index)] if node is not None and int(index) < len(node.children) else None
        chain.append(node)
    return all(n is not None and own_solid(n) for n in chain)


def apply_solidity(pack, edits) -> None:
    """edits: (path, solid). Not solid clears the node's own bit (its whole subtree drops out of collision);
    solid sets the bit on the node, its subtree and every group above it."""
    for path, solid in edits:
        node = find(pack, path)
        if node is None:
            raise KeyError(f"Unknown node {path!r}")
        if not solid:
            set_own_solid(node, False)
            continue
        for current in node.walk():
            set_own_solid(current, True)
        parts = path.split("/")
        for depth in range(1, len(parts)):
            parent = find(pack, "/".join(parts[:depth]))
            if parent is not None:
                set_own_solid(parent, True)


def bake_rotations(pack, paths) -> int:
    """Export step: fold the rotation/scale of the subtrees at `paths` into private copies of their meshes so
    every node in them ends up with an identity world rotation (positions stay in the matrices). The world
    geometry is unchanged. Needed because a ramp tilted by its node matrix lets a fast ball sink
    into it, and baked it collides (in-game test 14; engine cause open, see collision-research.md).

    Subtrees holding animated nodes or lights are left alone (their matrices are driven or oriented).
    Returns the number of meshes rebuilt."""
    from hbtools.build import transformed_mesh

    identity = np.identity(3)
    memo: dict[tuple, object] = {}
    baked = 0

    def unsafe(node) -> bool:
        return any(n.animation is not None or n.light_fields is not None for n in node.walk())

    def visit(node, old_parent, new_parent):
        nonlocal baked
        local = np.asarray(node.matrix, np.float64)
        world = old_parent @ local[:3, :3]
        inverse_new = np.linalg.inv(new_parent)
        matrix = np.identity(4)
        matrix[:3, :3] = inverse_new
        matrix[:3, 3] = inverse_new @ old_parent @ local[:3, 3]
        if node.mesh is not None and not np.allclose(world, identity, atol=1e-7):
            key = (id(node.mesh), np.round(world, 9).tobytes())
            if key not in memo:
                memo[key] = transformed_mesh(node.mesh, world)
                baked += 1
            node.mesh = memo[key]
        if not np.allclose(matrix, local, atol=1e-7):
            node.matrices[0] = matrix.astype(node.matrices.dtype)
        for child in node.children:
            if child is not None:
                visit(child, world, identity)

    seen = set()
    for path in paths:
        node = find(pack, path)
        if node is None or id(node) in seen or unsafe(node):
            continue
        seen.add(id(node))
        parent = np.asarray(world_matrix(pack, path), np.float64)[:3, :3] @ np.linalg.inv(
            np.asarray(node.matrix, np.float64)[:3, :3])
        visit(node, parent, parent)
    return baked


def restore_geometry(stripped) -> None:
    for node, mesh in reversed(stripped):
        node.mesh = mesh
