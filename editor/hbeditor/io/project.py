"""Versioned project storage. Native source line endings are preserved."""
import base64
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from ..viewport.camera import parse_pose
from ..model.backend import BACKENDS, Project
from ..model.ball_skin import BallSkin
from ..model.native_nodes import GLOW, NodeCopy, NodeEdit, NodeImport, NodePrefab, NodePrimitive
from ..model.native_textures import TextureEdit
from ..model.stage import Stage


def atomic_write(path: Path, content: bytes, mode: int | None = None) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            if mode is not None:
                temp.chmod(mode)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def save_project(path: Path, project: Project, state: dict[str, Any]) -> None:
    payload = {
        "version": 1, "backend": project.backend, "scene": project.stage.scene_index,
        "data_dir": str(project.data_dir) if project.data_dir else None,
        "script_name": project.script_name, "script": project.stage.text, "editor": state,
        "bookmarks": project.bookmarks,
        "node_edits": [
            {"path": e.path, "position": e.position, "rotation": e.rotation, "scale": e.scale}
            for e in project.node_edits
        ],
        "expanded_nodes": list(project.expanded_nodes),
        "node_copies": [copy_payload(c) for c in project.node_copies],
        "removed_nodes": list(project.removed_nodes),
        "texture_edits": [
            {"material": e.material, "png": base64.b64encode(e.png).decode("ascii")} for e in project.texture_edits
        ],
        "solidity": [[path, solid] for path, solid in project.solidity],
        "ball_skin": None if project.ball_skin is None else {
            "png": base64.b64encode(project.ball_skin.png).decode("ascii"), "repeats": project.ball_skin.repeats,
            "turn": project.ball_skin.turn},
    }
    atomic_write(path, json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))


def copy_payload(c) -> dict:
    if isinstance(c, NodeCopy):
        return {"source": c.source, "name": c.name}
    if isinstance(c, NodeImport):
        return {"import": c.source, "name": c.name, "position": c.position, "root": c.root, "glow": c.glow,
                "model": base64.b64encode(c.model).decode("ascii")}
    if isinstance(c, NodePrefab):
        return {"prefab": c.source, "scene": c.scene, "name": c.name, "position": c.position, "root": c.root}
    entry = {"primitive": c.kind, "name": c.name, "size": c.size, "position": c.position,
             "material": c.material, "root": c.root}
    if c.picture is not None:
        entry.update(picture=base64.b64encode(c.picture).decode("ascii"), stretch=c.stretch)
    return entry


def copy_entry(c: dict):
    if "import" in c:
        return NodeImport(str(c["name"]), base64.b64decode(c["model"], validate=True), str(c["import"]),
                          tuple(float(v) for v in c["position"])[:3], str(c.get("root", "")),
                          float(c.get("glow", GLOW)))
    if "primitive" in c:
        return NodePrimitive(str(c["name"]), str(c["primitive"]), tuple(float(v) for v in c["size"])[:3],
                             tuple(float(v) for v in c["position"])[:3], str(c.get("material", "")),
                             str(c.get("root", "")),
                             base64.b64decode(c["picture"], validate=True) if c.get("picture") else None,
                             bool(c.get("stretch", False)))
    if "prefab" in c:
        scene = c["scene"]
        if type(scene) is not int or not 0 <= scene <= 6:
            raise ValueError(f"bad prefab scene {scene!r}")
        return NodePrefab(str(c["name"]), scene, str(c["prefab"]), tuple(float(v) for v in c["position"])[:3],
                          str(c.get("root", "")))
    return NodeCopy(str(c["source"]), str(c["name"]))


def load_project(path: Path) -> tuple[Project, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("Unsupported HyperBowl project version")
    backend = payload.get("backend")
    index, script = payload.get("scene"), payload.get("script")
    script_name, data_dir = payload.get("script_name"), payload.get("data_dir")
    state = payload.get("editor", {})
    if (not isinstance(backend, str) or backend not in BACKENDS or type(index) is not int
            or not 1 <= index <= 6 or not isinstance(script, str) or not isinstance(state, dict)
            or (data_dir is not None and not isinstance(data_dir, str))
            or (script_name is not None and not isinstance(script_name, str))):
        raise ValueError("Invalid HyperBowl project metadata")
    stage = Stage.parse(script, index)
    try:
        edits = tuple(
            NodeEdit(str(e["path"]), *(tuple(float(v) for v in e[k])[:3] for k in ("position", "rotation", "scale")))
            for e in payload.get("node_edits", [])
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid node edits in project: {error}") from error
    expanded = payload.get("expanded_nodes", [])
    if not isinstance(expanded, list) or not all(isinstance(p, str) for p in expanded):
        raise ValueError("Invalid expanded_nodes in project")
    try:
        textures = tuple(TextureEdit(str(t["material"]), base64.b64decode(t["png"], validate=True))
                         for t in payload.get("texture_edits", []))
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid texture edits in project: {error}") from error
    try:
        copies = tuple(copy_entry(c) for c in payload.get("node_copies", []))
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid node copies in project: {error}") from error
    removed = payload.get("removed_nodes", [])
    if not isinstance(removed, list) or not all(isinstance(p, str) for p in removed):
        raise ValueError("Invalid removed_nodes in project")
    skin = payload.get("ball_skin")
    try:
        skin = None if skin is None else BallSkin(base64.b64decode(skin["png"], validate=True),
                                                  int(skin.get("repeats", 2)), float(skin.get("turn", 35.)))
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ValueError(f"Invalid ball skin in project: {error}") from error
    try:
        solidity = tuple((str(path), bool(solid)) for path, solid in payload.get("solidity", []))
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid solidity in project: {error}") from error
    bookmarks = {}
    try:
        for slot, name, pose in payload.get("bookmarks", []):
            if type(slot) is not int or not 1 <= slot <= 9 or not isinstance(name, str):
                raise ValueError("Invalid bookmark")
            bookmarks[slot] = (slot, name, parse_pose(pose))
    except (ValueError, TypeError) as error:
        raise ValueError(f"Invalid camera bookmarks: {error}") from error
    return Project(stage, backend, Path(data_dir) if data_dir else None, script_name, edits,
                   tuple(expanded), textures, copies, tuple(removed), solidity, skin, tuple(bookmarks.values())), state
