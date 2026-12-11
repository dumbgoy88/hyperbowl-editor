"""Project and validation boundary for format-specific implementations."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from . import native_scene
from .ball_skin import BallSkin
from .demo import DemoMeshes, template
from .meshes import MeshProvider
from .native_mesh import open_pack
from .native_nodes import NodeCopy, NodeEdit
from .native_textures import TextureEdit
from .schema import SCHEMA
from .stage import Diagnostic, Stage

DEMO_MESHES = DemoMeshes()
# The shipped filename slots and the runtime scenes differ for 3 through 5.
STAGE_NAMES = ("RegAlley", "Roman", "Ship", "SanFrancisco", "Forest", "Tokyo")
STAGE_FILE_NAMES = ("RegAlley", "Roman", "Forest", "Ship", "SanFrancisco", "Tokyo")


@dataclass(frozen=True)
class Project:
    stage: Stage
    backend: str
    data_dir: Path | None = None
    script_name: str | None = None
    # Native .dat node transforms (absolute instance poses), see model/native_nodes.py.
    node_edits: tuple[NodeEdit, ...] = ()
    # Node paths shown as their children instead of as one piece (see native_nodes.editable_nodes).
    expanded_nodes: tuple[str, ...] = ()
    # Replaced textures of level-owned materials (see native_textures.py).
    texture_edits: tuple[TextureEdit, ...] = ()
    # Duplicated level nodes, applied in order before node edits (see native_nodes.NodeCopy).
    node_copies: tuple[NodeCopy, ...] = ()
    # Original level nodes whose geometry is removed in-game (names stay for the scripts).
    removed_nodes: tuple[str, ...] = ()
    # (node path, solid) overrides of whether the ball collides with a node (native_nodes.apply_solidity).
    solidity: tuple[tuple[str, bool], ...] = ()
    # A picture wrapped around the player's ball (all six balls in common.dat; see ball_skin.py).
    ball_skin: BallSkin | None = None
    bookmarks: tuple[tuple[int, str, tuple], ...] = ()


class ProjectBackend(Protocol):
    key: str

    def open_stage(self, data_dir: Path, scene_index: int) -> Project: ...
    def mesh_provider(self, project: Project) -> MeshProvider: ...
    def validate(self, project: Project) -> tuple[Diagnostic, ...]: ...
    def export(self, project: Project) -> dict[str, bytes]: ...


def local_validation(stage: Stage, demo: bool) -> tuple[Diagnostic, ...]:
    issues = []
    entities = set()
    assets = set(DEMO_MESHES.names()) if demo else set()
    for line, record in enumerate(stage.lines, 1):
        tokens = record.tokens
        if not tokens:
            continue
        schema = SCHEMA.get(record.command, ())
        required = sum(field.width for field in schema)
        if len(tokens) - 1 < required or (record.command == "entity" and len(tokens) - 1 != required):
            issues.append(Diagnostic(line, f"{record.command} requires {required} arguments"))
            continue
        for field, _, values in record.parameters():
            try:
                field.decode(values)
            except ValueError as error:
                issues.append(Diagnostic(line, f"{field.name}: {error}"))
        if record.command != "entity":
            continue
        name, model = tokens[1:3]
        if name in entities:
            issues.append(Diagnostic(line, f"Duplicate entity name {name!r}"))
        entities.add(name)
        if not demo or model not in assets:
            issues.append(Diagnostic(line, f"Model {model!r} is unavailable"))
    return tuple(issues)


class DemoBackend:
    key = "demo"

    def open_stage(self, data_dir: Path, scene_index: int) -> Project:
        return Project(template(), self.key)

    def mesh_provider(self, project: Project) -> MeshProvider:
        return DEMO_MESHES

    def validate(self, project: Project) -> tuple[Diagnostic, ...]:
        return local_validation(project.stage, demo=True)

    def export(self, project: Project) -> dict[str, bytes]:
        return {"demo.stage.txt": project.stage.text.encode("utf-8")}


class NativeBackend:
    key = "native"

    def open_stage(self, data_dir: Path, scene_index: int) -> Project:
        if not 1 <= scene_index <= len(STAGE_NAMES):
            raise ValueError("Choose a game scene from 1 to 6")
        name = f"v5-{STAGE_FILE_NAMES[scene_index - 1]}scene{scene_index}.enc"
        path = native_scene.find_file(data_dir, name)
        if path is None:
            raise FileNotFoundError(f"Missing {name} in {data_dir}")
        text = native_scene.decode(path.read_bytes())
        stage = Stage.parse(text, scene_index)
        for record in stage.records:
            if record.command == "declare_scene":
                declared = stage.scene_for(record)
                if 1 <= declared <= len(STAGE_NAMES):
                    stage = Stage(stage.lines, declared)
                break
        return Project(stage, self.key, data_dir, path.name)

    def mesh_provider(self, project: Project) -> MeshProvider:
        return open_pack(project.data_dir, project.stage.scene_index)

    def validate(self, project: Project) -> tuple[Diagnostic, ...]:
        diagnostics = native_scene.validate(project.stage.text, project.data_dir)
        return local_validation(project.stage, demo=False) if diagnostics is None else diagnostics

    def export(self, project: Project) -> dict[str, bytes]:
        if not project.script_name:
            raise ValueError("Open a native stage before exporting its encoded script")
        files = {project.script_name: native_scene.encode(project.stage.text)}
        if (project.node_edits or project.texture_edits or project.node_copies or project.removed_nodes
                or project.ball_skin or project.solidity):
            files.update(export_level(project))
        return files


def export_level(project: Project) -> dict[str, bytes]:
    """Apply node edits to a fresh read of the original levelN.dat (verified in-game, test 2)."""
    from hbtools import dat

    from .native_nodes import applicable_roots, apply_edits

    scene = project.stage.scene_index
    level = native_scene.find_file(project.data_dir, f"level{scene}.dat") if project.data_dir else None
    common = native_scene.find_file(project.data_dir, "common.dat") if project.data_dir else None
    if level is None:
        raise FileNotFoundError(f"level{scene}.dat is missing from the project's Data folder")
    pack = dat.read_dat(level, common=common)
    from .native_nodes import apply_copies, remove_geometry
    sources = native_scene.PackSources(project.data_dir, pack.common)
    sources.packs[scene] = pack  # same-stage prefabs share this stream's resources
    added = apply_copies(pack, project.node_copies, applicable_roots(project.stage), sources)
    apply_edits(pack, applicable_roots(project.stage), project.node_edits, project.expanded_nodes)
    remove_geometry(pack, project.removed_nodes)  # after edits: pivots come from the full geometry
    from .native_nodes import apply_solidity, bake_rotations
    apply_solidity(pack, project.solidity)
    # Rotated ramps let the ball sink in unless baked (in-game test 14): bake edited/added nodes into their meshes.
    bake_rotations(pack, [path for _, _, path in added] + [edit.path for edit in project.node_edits])
    from .native_textures import apply_texture_edits
    apply_texture_edits(pack, project.texture_edits)
    files = {level.name: pack.to_bytes()}
    files.update(retarget_animations(project, pack))
    if project.ball_skin is not None:
        # The balls live in common.dat (shared by every lane). Edited in place: the level above refers to
        # these same objects, and their stream positions don't change.
        from .ball_skin import apply_ball_skin
        apply_ball_skin(pack.common, project.ball_skin)
        files["common.dat"] = pack.common.to_bytes()
    return files


def retarget_animations(project: Project, pack) -> dict[str, bytes]:
    """Moved nodes that the lane's fly-through animations also position (the ball's start point, real_ball):
    rewrite their tracks so the game uses the new position (in-game test 11)."""
    from .native_anims import retarget_files
    from .native_nodes import find, world_matrix
    moved = {}
    for edit in project.node_edits:
        node = find(pack, edit.path)
        if node is not None:
            moved[node.name] = world_matrix(pack, edit.path)[:3, 3]
    if not moved:
        return {}

    def read(name):
        path = native_scene.find_file(project.data_dir, name)
        return None if path is None else (path.name, path.read_bytes())
    return retarget_files(read, project.stage.text, moved)


BACKENDS: dict[str, ProjectBackend] = {"demo": DemoBackend(), "native": NativeBackend()}
