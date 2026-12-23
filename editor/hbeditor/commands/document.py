"""Single undo history shared by the script, inspector and viewport."""
from dataclasses import replace
from difflib import SequenceMatcher
from uuid import uuid4

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack

from ..model.backend import BACKENDS, Project
from ..model.demo import entity_line
from ..model.meshes import Instance, Vec3, instances
from ..model.native_nodes import NodeCopy, NodeEdit, NodeImport, NodePrefab, NodePrimitive
from ..model.schema import Field, Value
from ..model.stage import Record, Stage


def normalized(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Change(QUndoCommand):
    def __init__(self, document: "Document", stage: Stage, label: str,
                 selected: set[str], merge: int) -> None:
        super().__init__(label)
        self.document = document
        self.before = document.project
        self.after = replace(document.project, stage=stage) if isinstance(stage, Stage) else stage
        self.before_selection = document.selection
        self.after_selection = selected
        self.merge = merge

    def id(self) -> int:
        return self.merge or -1

    def mergeWith(self, other: QUndoCommand) -> bool:
        if not isinstance(other, Change) or self.merge != other.merge:
            return False
        self.after, self.after_selection = other.after, other.after_selection
        return True

    def undo(self) -> None:
        self.document.apply(self.before, self.before_selection)

    def redo(self) -> None:
        self.document.apply(self.after, self.after_selection)


class Document(QObject):
    changed = Signal()
    reset = Signal()
    textures_changed = Signal()
    selection_changed = Signal()

    def __init__(self, project: Project, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.selection: set[str] = set()
        self.selection_order = []
        self.undo = QUndoStack(self)
        self.provider = self.backend.mesh_provider(project)
        self.sync_textures()

    @property
    def backend(self):
        return BACKENDS[self.project.backend]

    @property
    def stage(self) -> Stage:
        return self.project.stage

    def open(self, project: Project) -> None:
        provider = BACKENDS[project.backend].mesh_provider(project)
        before = self.project, self.provider
        self.project, self.provider = project, provider
        try:
            self.sync_textures()
        except Exception:  # e.g. an added piece whose source is missing: keep the level that was open
            self.project, self.provider = before
            raise
        self.selection = set()
        self.selection_order.clear()
        self.undo.clear()
        self.reset.emit()
        self.changed.emit()
        self.selection_changed.emit()

    def _set_selection(self, ids):
        self.selection_order = [key for key in self.selection_order if key in ids]
        self.selection_order.extend(sorted(ids - self.selection))
        self.selection = set(ids)

    def select(self, ids: set[str]) -> None:
        if self.selection != ids:
            self._set_selection(ids)
            self.selection_changed.emit()

    def apply(self, project: Project, selected: set[str]) -> None:
        self.project = project
        self.sync_textures()
        next_selection = selected & self.selectable_ids()
        selection_changed = self.selection != next_selection
        self._set_selection(next_selection)
        self.changed.emit()
        if selection_changed:
            self.selection_changed.emit()

    def change(self, stage: Stage | Project, label: str, selected: set[str] | None = None,
               merge: int = 0) -> None:
        project = stage if isinstance(stage, Project) else replace(self.project, stage=stage)
        if project != self.project:
            self.undo.push(Change(self, project, label, self.selection if selected is None else selected, merge))

    # Native .dat nodes ---------------------------------------------------------------------
    def node_items(self) -> dict:
        nodes = getattr(self.provider, "node_items", None)
        return nodes(self.stage, self.project.expanded_nodes) if nodes else {}

    def sync_textures(self) -> None:
        """Push project-level pack changes (copies, textures) into the mesh provider."""
        copies = getattr(self.provider, "set_node_copies", None)
        dropped = bool(copies and copies(self.project.node_copies, self.stage))
        setter = getattr(self.provider, "set_texture_edits", None)
        dropped |= bool(setter and setter(self.project.texture_edits))
        if dropped:
            self.textures_changed.emit()

    def selected_nodes(self) -> dict:
        return {k: v for k, v in self.node_items().items() if k in self.selection}

    def copy_paths(self) -> set[str]:
        """Current paths of duplicated nodes (they are appended, so index >= the original child count)."""
        added = getattr(self.provider, "_added_copies", [])
        return {path for _, _, path in added}

    def copy_entry(self, path: str, name: str):
        """What duplicating the node at `path` adds: an added shape becomes a shape of its own (so scaling it changes
        its size and its texture keeps tiling); anything else a NodeCopy (shared meshes)."""
        names = {path_: node.name for _, node, path_ in getattr(self.provider, "_added_copies", [])}
        shape = next((c for c in self.project.node_copies
                      if isinstance(c, NodePrimitive) and c.name == names.get(path)), None)
        return replace(shape, name=name) if shape is not None else NodeCopy(path, name)

    def copied_solidity(self, pairs) -> tuple:
        """Solidity entries with those of each (source path, copy path) repeated for the copy, in order: a copy of a
        piece the ball rolls through is one too."""
        entries = list(self.project.solidity)
        for source, copy in pairs:
            entries += [(copy + path[len(source):], solid) for path, solid in self.project.solidity
                        if path == source or path.startswith(source + "/")]
        return tuple(entries)

    def duplicate_nodes(self) -> None:
        """Ctrl+D on level nodes: copy in place (shared meshes) and select the copies."""
        from ..model.native_nodes import NodeCopy
        nodes = self.selected_nodes()
        if not nodes:
            return
        names = {item.label for item in self.node_items().values()} | {c.name for c in self.project.node_copies}
        copies = list(self.project.node_copies)
        edits = {e.path: e for e in self.project.node_edits}
        origin = {}  # copy name -> the path it was copied from
        for item in nodes.values():
            n = 1
            while f"{item.label}_copy{n}" in names:
                n += 1
            names.add(f"{item.label}_copy{n}")
            origin[f"{item.label}_copy{n}"] = item.path
            copies.append(self.copy_entry(item.path, f"{item.label}_copy{n}"))
        project = replace(self.project, node_copies=tuple(copies))
        before = set(self.node_items())
        self.provider.set_node_copies(project.node_copies, self.stage)  # preview, to learn the copies' paths
        after = self._items_for(project)
        new_keys = set(after) - before
        # copies start at the source's pose so they appear exactly on top of it
        for key in new_keys:
            source = origin.get(after[key].label)
            if source in edits:
                e = edits[source]
                edits[after[key].path] = NodeEdit(after[key].path, e.position, e.rotation, e.scale)
        self.provider.set_node_copies(self.project.node_copies, self.stage)  # back; change() re-syncs
        project = replace(project, node_edits=tuple(edits[k] for k in sorted(edits)), solidity=self.copied_solidity(
            (origin[after[key].label], after[key].path) for key in sorted(new_keys) if after[key].label in origin))
        self.change(project, "Duplicate", new_keys)

    def paste_nodes(self, keys, offset=(0., 0., 0.)) -> list[str]:
        """Copy the level nodes `keys` (still in the stage) and move the copies by `offset`, as one undo step."""
        keys = [key for key in keys if key in self.node_items()]
        if not keys:
            return []
        self.undo.beginMacro("Paste")
        try:
            self.select(set(keys))
            self.duplicate_nodes()
            pasted = sorted(self.selection - set(keys))
            if pasted and any(offset):
                self.move_nodes({key: tuple(map(float, offset)) for key in pasted}, "Paste")
        finally:
            self.undo.endMacro()
        return pasted

    def unique_name(self, stem: str) -> str:
        names = {item.label for item in self.node_items().values()} | {c.name for c in self.project.node_copies}
        stem = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in stem)[:40] or "prefab"
        n = 1
        while f"{stem}{n}" in names:
            n += 1
        return f"{stem}{n}"

    def add_entries(self, entries, label: str) -> list[str]:
        """Append added-node entries (primitives, prefabs), select them, return their node keys in order."""
        if not entries or not hasattr(self.provider, "set_node_copies"):
            return []
        project = replace(self.project, node_copies=self.project.node_copies + tuple(entries))
        before = set(self.node_items())
        try:
            self.provider.set_node_copies(project.node_copies, self.stage)
            after = self._items_for(project)
        finally:
            self.provider.set_node_copies(self.project.node_copies, self.stage)
        new_keys = [k for k in after if k not in before]
        new_keys.sort(key=lambda k: [int(x) if x.isdigit() else x for x in after[k].path.split("/")])
        self.change(project, label, set(new_keys))
        return new_keys

    def add_primitive(self, kind: str, position, size=(2., 2., 2.), material: str = "") -> str | None:
        """Add a generated shape to the stage's level and select it. Returns its node key."""
        entry = NodePrimitive(self.unique_name(kind), kind, tuple(map(float, size)), tuple(map(float, position)),
                              material)
        return next(iter(self.add_entries([entry], f"Add {kind}")), None)

    def add_prefab(self, scene: int, source: str, position, stem: str = "") -> str | None:
        """Place a model from any game pack (0 = common.dat) with its base at `position`. Returns its key."""
        if not stem:
            from ..model.native_nodes import find
            from ..model.prefabs import pack_for
            sources = getattr(self.provider, "sources", None)
            node = find(pack_for(sources, int(scene)), source) if sources is not None else None
            stem = node.name if node is not None else source.rsplit("/", 1)[-1]
        name = self.unique_name(stem)
        entry = NodePrefab(name, int(scene), source, tuple(map(float, position)))
        return next(iter(self.add_entries([entry], f"Place {stem}")), None)

    def add_import(self, model: bytes, source: str, position, stem: str = "", glow: float | None = None) -> str | None:
        """Place an imported model (`importers.pack_model` bytes, game units, base at its origin) with its base at
        `position`. Returns its node key."""
        stem = stem or source.rsplit(".", 1)[0] or "model"
        entry = NodeImport(self.unique_name(stem), model, source, tuple(map(float, position)))
        if glow is not None:
            entry = replace(entry, glow=float(glow))
        return next(iter(self.add_entries([entry], f"Import {source or stem}")), None)

    def import_for(self, key: str) -> NodeImport | None:
        item = self.node_items().get(key)
        if item is None:
            return None
        return next((c for c in self.project.node_copies if isinstance(c, NodeImport) and c.name == item.label), None)

    def set_import(self, key: str, **changes) -> None:
        """Change an imported model's settings (e.g. glow); its node keeps its path and any edit."""
        entry = self.import_for(key)
        if entry is None:
            return
        updated = replace(entry, **changes)
        if updated != entry:
            copies = tuple(updated if c is entry else c for c in self.project.node_copies)
            self.change(replace(self.project, node_copies=copies), f"Edit {entry.name}")

    # Removing original geometry -------------------------------------------------------------
    def removable(self, key: str) -> bool:
        item = self.node_items().get(key)
        return bool(item) and item.path not in self.copy_paths()

    def remove_geometry(self, keys) -> int:
        """Hide original level nodes in-game (their meshes are dropped on export, names stay)."""
        items = self.node_items()
        paths = {items[k].path for k in keys if k in items and self.removable(k)}
        paths -= set(self.project.removed_nodes)
        if not paths:
            return 0
        removed = tuple(sorted({*self.project.removed_nodes, *paths}))
        self.change(replace(self.project, removed_nodes=removed), "Remove geometry", set())
        return len(paths)

    def restore_geometry(self, keys=None) -> int:
        items = self.node_items()
        paths = set(self.project.removed_nodes) if keys is None else {items[k].path for k in keys if k in items}
        kept = tuple(p for p in self.project.removed_nodes if p not in paths)
        if kept == self.project.removed_nodes:
            return 0
        count = len(self.project.removed_nodes) - len(kept)
        self.change(replace(self.project, removed_nodes=kept), "Restore geometry")
        return count

    def is_removed(self, key: str) -> bool:
        item = self.node_items().get(key)
        return bool(item) and item.path in self.project.removed_nodes

    # Transform helpers ------------------------------------------------------------------------
    def node_pose(self, key: str):
        item = self.node_items()[key]
        edit = next((e for e in self.project.node_edits if e.path == item.path), None)
        return edit or NodeEdit(item.path, item.pivot)

    def reset_transform(self, keys) -> None:
        items = self.node_items()
        edits = {items[k].path: NodeEdit(items[k].path, items[k].pivot) for k in keys if k in items}
        if edits:
            self.set_node_edits(edits, "Reset transform")

    def move_nodes(self, offsets: dict, label: str) -> None:
        """key -> (dx, dy, dz) added to each node's current position."""
        edits = {}
        for key, delta in offsets.items():
            pose = self.node_pose(key)
            edits[pose.path] = replace(pose, position=tuple(float(p + d) for p, d in zip(pose.position, delta)))
        if edits:
            self.set_node_edits(edits, label)

    def duplicate_array(self, count: int, offset, rotation=(0., 0., 0.)) -> list[str]:
        """Copy each selected node `count` times, the i-th copy moved by i*offset and turned by i*rotation."""
        nodes = self.selected_nodes()
        if not nodes or count < 1:
            return []
        copies = list(self.project.node_copies)
        names = {item.label for item in self.node_items().values()} | {c.name for c in copies}
        plan = []
        origin = {}  # copy name -> the path it was copied from
        for key, item in nodes.items():
            n = 1
            for i in range(1, count + 1):
                while f"{item.label}_copy{n}" in names:
                    n += 1
                name = f"{item.label}_copy{n}"
                names.add(name)
                copies.append(self.copy_entry(item.path, name))
                plan.append((name, self.node_pose(key), i))
                origin[name] = item.path
        project = replace(self.project, node_copies=tuple(copies))
        before = set(self.node_items())
        try:
            self.provider.set_node_copies(project.node_copies, self.stage)
            after = self._items_for(project)
        finally:
            self.provider.set_node_copies(self.project.node_copies, self.stage)
        by_name = {v.label: (k, v) for k, v in after.items() if k not in before}
        edits = {e.path: e for e in self.project.node_edits}
        for name, pose, i in plan:
            key, item = by_name[name]
            position = tuple(float(p + i * o) for p, o in zip(pose.position, offset))
            turn = tuple(float(r + i * d) for r, d in zip(pose.rotation, rotation))
            edits[item.path] = NodeEdit(item.path, position, turn, pose.scale)
        project = replace(project, node_edits=tuple(edits[k] for k in sorted(edits)), solidity=self.copied_solidity(
            (origin[name], by_name[name][1].path) for name, _, _ in plan))
        keys = [by_name[name][0] for name, _, _ in plan]
        self.change(project, f"Array ×{count}", set(keys))
        return keys

    def primitive_for(self, key: str) -> NodePrimitive | None:
        item = self.node_items().get(key)
        if item is None:
            return None
        return next((c for c in self.project.node_copies
                     if isinstance(c, NodePrimitive) and c.name == item.label), None)

    def set_primitive(self, key: str, **changes) -> None:
        """Change a primitive's kind/size/material (its node keeps its path and any move/rotate edit)."""
        entry = self.primitive_for(key)
        if entry is None:
            return
        updated = replace(entry, **changes)
        copies = tuple(updated if c is entry else c for c in self.project.node_copies)
        self.change(replace(self.project, node_copies=copies), f"Edit {entry.name}")

    def delete_nodes(self) -> bool:
        """Delete selected added nodes; selected original nodes get their geometry removed instead. Selected
        script commands go in the same undo step.

        Originals are never deleted from the pack (scripts refer to them by name). Returns True if handled.
        """
        from ..model.native_nodes import remap_after_delete
        nodes = self.selected_nodes()
        if not nodes:
            return False
        copy_paths = self.copy_paths()
        targets = sorted((i.path for i in nodes.values() if i.path in copy_paths),
                         key=lambda p: [int(x) if x.isdigit() else x for x in p.split("/")], reverse=True)
        originals = [k for k, i in nodes.items() if i.path not in copy_paths]
        project = replace(self.project, stage=self.stage.remove(self.selection))
        # Originals come first among their siblings, so deleting added nodes doesn't renumber them.
        project = replace(project, removed_nodes=tuple(sorted(
            {*project.removed_nodes, *(nodes[k].path for k in originals)})))
        if not targets:
            self.change(project, "Remove geometry", set())  # originals keep their names for the scripts
            return True
        added = {path: twin.name for _, twin, path in getattr(self.provider, "_added_copies", [])}
        for path in targets:  # deepest/highest index first keeps earlier paths valid
            name = added.get(path)
            gone = next(c for c in project.node_copies if c.name == name)
            inside = lambda c, path=path: isinstance(c, NodeCopy) and (  # noqa: E731
                c.source == path or c.source.startswith(path + "/"))
            if isinstance(gone, NodeCopy):
                # copies of the deleted copy are rebased onto its source (identical content, sub-paths kept)
                copies = [replace(c, source=gone.source + c.source[len(path):]) if inside(c) else c
                          for c in project.node_copies if c.name != name]
            else:
                # a deleted primitive takes its own copies with it
                copies = [c for c in project.node_copies if c.name != name and not inside(c)]
            remap = lambda p, path=path: remap_after_delete(p, path)  # noqa: E731
            copies = [c if not isinstance(c, NodeCopy) else replace(c, source=remap(c.source))
                      for c in copies if not isinstance(c, NodeCopy) or remap(c.source) is not None]
            edits = [replace(e, path=remap(e.path)) for e in project.node_edits if remap(e.path) is not None]
            expanded = [remap(p) for p in project.expanded_nodes if remap(p) is not None]
            removed = [remap(p) for p in project.removed_nodes if remap(p) is not None]
            solidity = [(remap(p), s) for p, s in project.solidity if remap(p) is not None]
            project = replace(project, node_copies=tuple(copies), node_edits=tuple(edits),
                              expanded_nodes=tuple(expanded), removed_nodes=tuple(removed),
                              solidity=tuple(solidity))
        self.change(project, "Delete selection" if originals else "Delete copies", set())
        return True

    def set_texture(self, material: str, png: bytes | None, label: str) -> None:
        """Replace (png bytes) or revert (None) a level material's texture."""
        from ..model.native_textures import TextureEdit
        edits = {edit.material: edit for edit in self.project.texture_edits}
        if png is None:
            edits.pop(material, None)
        else:
            edits[material] = TextureEdit(material, png)
        self.change(replace(self.project, texture_edits=tuple(edits[k] for k in sorted(edits))), label)

    def is_solid(self, key: str) -> bool | None:
        """Whether the ball collides with a level node (None for things that aren't level nodes)."""
        item = self.node_items().get(key)
        pack = getattr(self.provider, "pack", None)
        if item is None or pack is None:
            return None
        from ..model.native_nodes import find, own_solid
        parts = item.path.split("/")
        chain = ["/".join(parts[:depth]) for depth in range(1, len(parts) + 1)]
        own = {}
        for path in chain:
            node = next((r for r in pack.roots if r.name == path), None) if "/" not in path else find(pack, path)
            if node is None:
                return None
            own[path] = own_solid(node)
        for path, solid in self.project.solidity:  # same rules, in the same order, as apply_solidity
            for current in chain:
                if not solid and current == path:
                    own[current] = False
                elif solid and (current == path or current.startswith(path + "/") or path.startswith(current + "/")):
                    own[current] = True
        return all(own.values())

    def set_solid(self, keys, solid: bool) -> int:
        """Make level nodes solid (the ball bumps into them) or not. Returns how many changed."""
        items = self.node_items()
        changed = [items[k].path for k in keys if k in items and self.is_solid(k) is not None
                   and self.is_solid(k) != solid]
        if not changed:
            return 0
        entries = [entry for entry in self.project.solidity if entry[0] not in changed]
        entries += [(path, solid) for path in changed]
        self.change(replace(self.project, solidity=tuple(entries)), "Solid" if solid else "Not solid")
        return len(changed)

    def set_ball_skin(self, skin) -> None:
        """Wrap a picture around the player's ball (a BallSkin), or None for the game's own balls."""
        label = "Remove ball skin" if skin is None else "Ball skin"
        self.change(replace(self.project, ball_skin=skin), label)

    def can_expand(self, key: str) -> bool:
        item = self.node_items().get(key)
        edited = {edit.path for edit in self.project.node_edits}
        return (bool(item) and item.path not in edited and item.path not in self.project.removed_nodes
                and self.provider.node_has_children(key))

    def expand_node(self, key: str) -> None:
        """Show a node as its children. Refused for an edited node (edits must stay on disjoint subtrees)."""
        if not self.can_expand(key):
            return
        path = self.node_items()[key].path
        project = replace(self.project, expanded_nodes=tuple(sorted({*self.project.expanded_nodes, path})))
        children = {k for k, v in self._items_for(project).items() if v.path.startswith(path + "/")}
        self.change(project, f"Expand {self.node_label(key)}", children)

    def parent_path(self, key: str) -> str | None:
        item = self.node_items().get(key)
        if not item or item.path.count("/") < 2:
            return None
        return item.path.rsplit("/", 1)[0]

    def can_collapse(self, key: str) -> bool:
        parent = self.parent_path(key)
        if parent is None:
            return False
        return not any(edit.path.startswith(parent + "/") and not edit_is_default(self, edit)
                       for edit in self.project.node_edits)

    def collapse_node(self, key: str) -> None:
        """Show a node's parent as one piece again (refused while any child under it is edited)."""
        if not self.can_collapse(key):
            return
        parent = self.parent_path(key)
        project = replace(
            self.project,
            expanded_nodes=tuple(p for p in self.project.expanded_nodes if not (p == parent or p.startswith(parent + "/"))),
            node_edits=tuple(e for e in self.project.node_edits if not e.path.startswith(parent + "/")),
        )
        selected = {k for k, v in self._items_for(project).items() if v.path == parent}
        self.change(project, "Collapse", selected)

    def _items_for(self, project) -> dict:
        nodes = getattr(self.provider, "node_items", None)
        return nodes(project.stage, project.expanded_nodes) if nodes else {}

    def instances(self) -> tuple[Instance, ...]:
        """Script instances, with native level roots replaced by their editable child nodes."""
        base = instances(self.stage)
        nodes = self.node_items()
        if not nodes:
            return base
        roots = self.provider.node_roots()
        kept = tuple(item for item in base if item.model.casefold() not in roots)
        edits = {edit.path: edit for edit in self.project.node_edits}
        removed = set(self.project.removed_nodes)
        added = []
        for key, item in nodes.items():
            if item.path in removed:
                continue
            edit = edits.get(item.path)
            pose = (edit.position, edit.rotation, edit.scale) if edit else (item.pivot, (0., 0., 0.), (1., 1., 1.))
            if self.node_kind(key):
                pose = (*pose[:2], (1., 1., 1.))  # a light/marker has no shape in the game: scaling shows nothing
            added.append(Instance(key, key, *pose, transformable=True))
        return kept + tuple(added)

    def node_kind(self, key: str) -> str:
        """'light' / 'marker' for level nodes with nothing visible in the game, else ''."""
        kind = getattr(self.provider, "node_kind", None)
        return kind(key) if kind else ""

    def node_label(self, key: str) -> str:
        item = self.node_items().get(key)
        return item.label if item else key

    def reveal_object(self, name: str) -> bool:
        """Select the level node an object is placed on (placement's node name), expanding groups."""
        from ..model.objects import related_records
        placement = next((r for r in related_records(self.stage, name) if r.command == "placement"), None)
        if placement is None or len(placement.tokens) < 5:
            return False
        return self.reveal_node(placement.tokens[4])

    def reveal_node(self, node_name: str) -> bool:
        """Select the editable node named `node_name`, expanding its ancestors (undoable like any expand)."""
        target = node_name.casefold()
        for _ in range(8):  # each pass expands one level
            items = self.node_items()
            hit = next((k for k, v in items.items() if v.label.casefold() == target), None)
            if hit:
                self.select({hit})
                return True
            pack = getattr(self.provider, "pack", None)
            if pack is None:
                return False
            frontier = next((k for k, v in items.items() if _contains(self.provider._nodes[k][1], target)), None)
            if frontier is None or not self.can_expand(frontier):
                return False
            self.expand_node(frontier)
        return False

    def selectable_ids(self) -> set[str]:
        return {record.id for record in self.stage.records} | set(self.node_items())

    def set_node_edits(self, edits: dict, label: str) -> None:
        """edits: path -> NodeEdit (replaces any previous edit of that node)."""
        merged = {edit.path: edit for edit in self.project.node_edits}
        merged.update(edits)
        paths = {node.name: path for _, node, path in getattr(self.provider, "_added_copies", [])}
        copies = list(self.project.node_copies)
        for i, entry in enumerate(copies):
            if isinstance(entry, NodePrimitive):
                edit = edits.get(paths.get(entry.name))
                if edit and edit.scale != (1., 1., 1.):
                    size = tuple(length * scale for length, scale in zip(entry.size, edit.scale))
                    copies[i] = replace(entry, size=size)
                    merged[edit.path] = replace(edit, scale=(1., 1., 1.))
        self.change(replace(self.project, node_copies=tuple(copies),
                            node_edits=tuple(merged[k] for k in sorted(merged))), label)

    def script(self, text: str, merge: int = 0) -> None:
        if normalized(self.stage.text) == text:
            return
        if "\r\n" in self.stage.text:
            text = preserve_endings(self.stage.text, text)
        self.change(Stage.parse(text, self.stage.scene_index, self.stage), "Edit script", merge=merge)

    def set_field(self, ids: set[str], field: Field, offset: int, value: Value) -> None:
        edits = {record.id: record.with_value(field, offset, value)
                 for record in self.stage.records if record.id in ids}
        self.change(self.stage.update(edits), f"Edit {field.name}")

    def set_component(self, ids: set[str], field: Field, offset: int, axis: int, value: float) -> None:
        edits = {}
        for record in self.stage.records:
            if record.id not in ids:
                continue
            values = list(field.decode(record.tokens[1 + offset:1 + offset + field.width]))
            values[axis] = value
            edits[record.id] = record.with_value(field, offset, tuple(values))
        self.change(self.stage.update(edits), f"Edit {field.name} {'XYZ'[axis]}")

    def delete(self) -> None:
        self.change(self.stage.remove(self.selection), "Delete selection", set())

    def copy(self) -> str:
        return "".join(record.raw for record in self.stage.records if record.id in self.selection)

    def paste(self, text: str, label: str = "Paste commands") -> None:
        records = Stage.parse(text).records
        names = {r.label for r in self.stage.records if r.command in ("entity", "object")}
        rename = {}
        for record in records:
            if record.command not in ("entity", "object"):
                continue
            name = record.label
            candidate = name
            suffix = 2
            while candidate in names:
                candidate = f"{name}_{suffix}"
                suffix += 1
            names.add(candidate)
            if candidate != name:
                rename[name] = candidate
        added = []
        for record in records:
            if record.command in ("entity", "object", "placement", "physics") and record.label in rename:
                record = record.with_value(Field("Name"), 0, rename[record.label])
            added.append(record)
        self.change(self.stage.append(tuple(added)), label, {r.id for r in added})

    def place(self, model: str, position: Vec3) -> None:
        if self.project.backend != "demo" or model not in self.provider.names():
            return
        record = Record(uuid4().hex, entity_line(model, model, position))
        self.paste(record.raw, f"Place {model}")


def preserve_endings(before: str, after: str) -> str:
    original = before.split("\n")
    updated = after.split("\n")
    endings = {index: "\r" for index, line in enumerate(original[:-1]) if line.endswith("\r")}
    default = "\r" if len(endings) >= len(original) / 2 else ""
    old_lines = [line.removesuffix("\r") for line in original]
    matcher = SequenceMatcher(None, old_lines, updated, autojunk=False)
    for kind, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        for index in range(new_start, min(new_end, len(updated) - 1)):
            old = old_start + index - new_start
            ending = endings.get(old, "") if kind in ("equal", "replace") and old < old_end else default
            updated[index] += ending
    return "\n".join(updated)


def edit_is_default(document: "Document", edit: NodeEdit) -> bool:
    from ..model.native_nodes import is_default
    item = next((i for i in document.node_items().values() if i.path == edit.path), None)
    return item is not None and is_default(item, edit)


def _contains(node, name: str) -> bool:
    return any(child is not None and (child.name.casefold() == name or _contains(child, name))
               for child in node.children)
