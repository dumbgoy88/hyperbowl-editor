# HyperBowl desktop editor

## Done

- The PySide6 editor opens on the procedural lane template. Viewport picking, camera tools, snapped transforms, multi-selection, drag-to-place, undo and redo, the typed Properties inspector, and the live script diagnostics are wired to one document.
- Project JSON stores script and editor state. Preferences store game paths, and Recent Projects offers saved files. Install saves a timestamped backup before publishing, and Restore Originals restores the latest active backup for that Data folder. Temporary-directory tests cover new files, replacement, restoration, and a partial-write failure.
- Native script IO uses the optional scene codec and validator with the common script. All six local retail stage scripts exported byte-identically with zero validator errors. Inspector field names and types come from the native format metadata.
- The optional DAT provider previews static loaded models in the viewport. The Classic level uploaded 24 material batches in Xvfb. The demo screenshot is at `research/screens/editor.png` (gitignored).
- With the retail disc fixtures, the full offscreen suite reported 21 passed, one GL skip, and 258 passed subtests. Under Xvfb with software OpenGL, all 12 editor tests passed. The game installation was read only, and the launcher was not run during testing.

## Native level editing (Claude, 2026-12-03)

- `model/native_nodes.py`: editable frontier = children of loaded level roots, plus children of `Project.expanded_nodes`.
  `NodeEdit` holds an absolute pose. Export applies `L' = P^-1 · (pose · T(-pivot)) · P · L`. Pivots always come from the
  unedited pack. An edited node can't expand and edited parts block collapse, so edits stay disjoint.
- Viewport instance ids are `node:<root>/<i>/<j>`. Meshes are pivot-relative. Nodes without level geometry draw the models
  the scripts place on them (`native_mesh.placed_models`), else a small orange marker cube.
- `Document`: `set_node_edits`, `expand_node`, `collapse_node`, `instances()`. Undo now snapshots the whole `Project`.
- Export writes `levelN.dat` only when node edits exist. `.hbproj` stores `node_edits` and `expanded_nodes`.
- Verified in-game through the editor's own export/install/restore code (docs/progress/ingame.md, test 3).
- `tools/editor_shot.py` screenshots the real editor (GPU) on a stage, with optional --expand/--select/--move.

## In progress

- The editor shell is complete. Native gameplay integration remains open.

## Next

- Verify an installed native script edit in the game through the backup and restore workflow.
- Resolve native marker transforms, animation, and the coordinate conversion before adding native drag placement, gizmos, and DAT authoring.

## Architecture notes

- `model/stage.py` retains raw lines and editor IDs. `commands/document.py` keeps one undo history for text edits and structured edits.
- `views/` owns Qt docks and dialogs. `viewport/` owns the camera, buffered core-profile renderer, GPU picking, and temporary gizmo previews. `io/` saves project JSON and installs the backend's file set only after making a backup.
- Native scene validation reads the sibling common script and uses `hbtools.scene` when available. The demo uses its own entity commands and meshes.
- `model/native_mesh.py` reads `hbtools.dat.read_dat` and reuses the format exporter's polygon triangulation and texture selection. It applies each node's local matrix and batches the transformed geometry by material. Native model conversion uses the declared runtime scene ID to pick the level pack.

## Gotchas

- Original script file suffixes 3–5 do not match the IDs in their decoded `declare_scene` commands. Open Game Stage selects by shipped filename suffix. The Outliner uses the declared ID.
- Preserve the encoded script's terminal byte and original line endings. Some files include a space before the decoded `0xFF` terminator.
- Native preview shows static geometry from applicable `load` commands. Marker-attached objects, texture animation, and game lighting are pending. The install backend emits the encoded script only.
- Qt's XCB platform can create an EGL context. Use the raw OpenGL vertex attribute function for VBO offsets so PyOpenGL does not require a GLX context. Qt's offscreen plugin may lack OpenGL entirely.

## Adapter interfaces

```python
Stage.parse(text: str, scene_index: int = 1, previous: Stage | None = None) -> Stage
Stage.text: str
Stage.records: tuple[Record, ...]

MeshProvider.names(self) -> tuple[str, ...]
MeshProvider.meshes(self, name: str) -> tuple[Mesh, ...]
game_to_editor(positions: NDArray[np.float32]) -> NDArray[np.float32]

ProjectBackend.open_stage(self, data_dir: Path, scene_index: int) -> Project
ProjectBackend.mesh_provider(self, project: Project) -> MeshProvider
ProjectBackend.validate(self, project: Project) -> tuple[Diagnostic, ...]
ProjectBackend.export(self, project: Project) -> dict[str, bytes]

save_project(path: Path, project: Project, state: dict[str, Any]) -> None
load_project(path: Path) -> tuple[Project, dict[str, Any]]
```

A mesh contains positions, triangle indices, UVs, normals, an optional RGB or RGBA texture, and a flat color. A project holds the stage, backend key, optional Data directory, and optional encoded script filename. A diagnostic carries one-based line number, message, and severity. Exported files are keyed by flat game Data filenames.
