"""Prefab catalog (curated props from the original packs) and pack browsing for the Prefabs dock.

The catalog (data/prefabs.json) only names nodes; geometry always comes from the user's own game files.
"""
from dataclasses import dataclass
import json
from pathlib import Path

STAGES = {0: "Bowling", 1: "Classic", 2: "Rome", 3: "High Seas", 4: "San Francisco 2099", 5: "Yosemite",
          6: "Tokyo"}
CATALOG = Path(__file__).resolve().parent.parent / "data" / "prefabs.json"


@dataclass(frozen=True)
class Prefab:
    id: str
    label: str
    category: str
    scene: int
    path: str
    node: str
    tags: tuple[str, ...] = ()
    tris: int = 0
    size: tuple[float, float, float] = (0., 0., 0.)
    animated: bool = False

    @property
    def stem(self) -> str:
        return self.id.replace("-", "_")

    def matches(self, text: str) -> bool:
        text = text.casefold().strip()
        return not text or any(text in value.casefold()
                               for value in (self.label, self.category, self.node, *self.tags))


def load_catalog(path: Path = CATALOG) -> tuple[Prefab, ...]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    result = []
    for entry in payload.get("prefabs", []):
        try:
            result.append(Prefab(str(entry["id"]), str(entry["label"]), str(entry["category"]),
                                 int(entry["scene"]), str(entry["path"]), str(entry["node"]),
                                 tuple(map(str, entry.get("tags", ()))), int(entry.get("tris", 0)),
                                 tuple(float(v) for v in entry.get("size", (0, 0, 0)))[:3],
                                 bool(entry.get("animated", False))))
        except (KeyError, TypeError, ValueError):
            continue
    return tuple(result)


def pack_for(sources, scene: int):
    """The pack for a scene: 0 is common.dat (sources.common), 1-6 the level packs."""
    return sources.common if scene == 0 else sources(scene)


def subtree_triangles(node) -> int:
    return sum(len(p.corners) - 2 for n in node.walk() if n.mesh is not None for p in n.mesh.polygons)


def children(pack, path: str | None):
    """(child path, node) under `path` (None = the pack's roots), skipping empty slots."""
    if path is None:
        return [(root.name, root) for root in pack.roots]
    from .native_nodes import find
    node = find(pack, path)
    if node is None:
        return []
    return [(f"{path}/{i}", child) for i, child in enumerate(node.children) if child is not None]
