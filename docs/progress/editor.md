# HyperBowl desktop editor

## Done

- Created the PySide6 editor shell, demo stage, project and installation IO, and guarded native scene adapter.
- The main window constructs on Qt's offscreen platform. On isolated Xvfb with Mesa software OpenGL, the demo renders and the color-ID buffer returns a stage record ID.
- Initial screenshot is at `research/screens/editor.png` (gitignored). No game was launched and no files were written to the game installation.

## In progress

- Use the scene format library's exported field metadata to generate native inspector fields.
- Verify interaction, undo, script diagnostics, and install/restore using temporary files. Refresh the screenshot with an item selected.

## Next

- Run the offscreen test suite and a GL interaction smoke test. Add launch and controls to the README.
- Connect a native DAT mesh provider if the format integration is ready. Marker-based placements and native pack authoring are separate from the demo's free transforms.

## Architecture notes

- `model/stage.py` retains raw lines and editor IDs. `commands/document.py` keeps one undo history for text edits and structured edits.
- `views/` owns Qt docks and dialogs. `viewport/` owns the camera, buffered core-profile renderer, GPU picking, and temporary gizmo previews. `io/` saves project JSON and installs the backend's file set only after making a backup.
- Native scene validation reads the sibling common script and uses `hbtools.scene` when available. The demo uses its own entity commands and meshes.

## Gotchas

- Original script file suffixes 3–5 do not match the IDs in their decoded `declare_scene` commands. Open Game Stage selects by shipped filename suffix. The Outliner uses the declared ID.
- Preserve the encoded script's terminal byte and original line endings. Some files include a space before the decoded `0xFF` terminator.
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
