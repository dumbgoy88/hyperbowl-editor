# Guide: level model, undo and project files (`model/`, `commands/`, `io/`)

Covers everything between the UI and the game files. Formats are in `tools/hbtools/AGENTS.md`. Git rules and setup:
root `AGENTS.md`, `HANDOFF.md`.

## Where things are
| File | Purpose |
|---|---|
| `commands/document.py` | `Document`: current `Project`, selection, undo stack, every edit operation |
| `model/backend.py` | `Project`, demo/native backends, `export_level` (the export pipeline) |
| `model/native_nodes.py` | Node edits, copies, primitives, prefabs, imports, solidity, rotation baking |
| `model/native_mesh.py`, `meshes.py` | Pack → viewport meshes; `Instance`/`Mesh` contract |
| `model/native_textures.py`, `texture_library.py`, `ball_skin.py` | Material pictures, texture sources, ball skins |
| `model/native_anims.py` | Keeps each lane's fly-through GAF in step with a moved ball start |
| `model/stage.py`, `schema.py`, `objects.py`, `settings.py` | Lossless script text, field definitions, per-object grouping, gameplay settings |
| `model/native_scene.py`, `pristine.py` | Find/decode game files; pre-editor originals |
| `model/prefabs.py`, `thumbnails.py`, `spawn.py`, `demo.py` | Prefab catalog, previews, spawn advisory, starter lane |
| `io/project.py`, `io/install.py` | `.hbproj` save/load; backup-first install and restore |

## Rules
- Every undoable edit goes through `Document.change(...)` with a **new** `Project`/`Stage`. Undo snapshots the whole
  project, so never mutate one in place.
- **Always build from pre-editor originals** (`native_scene.find_file` → `pristine.py`). Reading an installed file
  directly would bake old edits in twice.
- Viewport and project ids are paths: `node:<root>/<i>/<j>` in the viewport, `<root>/<i>/<j>` in the project. Child
  indices keep the original slots. After deletions, use `remap_after_delete`.
- `NodeEdit` holds an absolute pose around the *unedited* node's pivot (maths in the `native_nodes.py` docstring). An
  edited node can't be expanded, and edited parts can't be collapsed.
- `Project.node_copies` is one ordered list of `NodeCopy`/`NodePrimitive`/`NodePrefab`/`NodeImport`. Order matters.
- Old `.hbproj` files must still load: give new saved fields a default.
- A copy must also carry its source's solidity (`Document.copied_solidity`): entries are per path.
- Export bakes static rotations into meshes (`bake_rotations`). Rotated slopes don't collide properly otherwise.
- Materials: a private picture is a deep copy named `<shape>_picture`. `animate_uvs` scrolls materials by **name**, so
  a copy of a scrolling texture stays still. Imports need emission (`glow`, default 0.4); 0 renders black in-game.
- Ball start: the lane's `<lane>_start.gaf` holds `real_ball` in every frame and overrides the pack, so
  `backend.retarget_animations` rewrites it too. A raised start drops onto whatever is below.
- Bump `thumbnails.VERSION` when the thumbnail look changes.

## Adding a feature that reaches the game
1. Data on `Project` or a `node_copies` entry → 2. apply it in `native_nodes`, called from `backend.export_level` →
3. save/load in `io/project.py` → 4. a `Document` method (undoable) → 5. UI in `views/` or `viewport/` →
6. tests for undo, save/reopen and the re-parsed export → 7. an in-game check if it changes what the engine sees.

## Known gaps
In-game effect of moving or scaling empty points is untested. `level_materials` ignores prefab materials.

## Tests
Nodes: `test_native_nodes`, `test_native_editing`, `test_solidity`, `test_bake_rotations`, `test_copy_paste_scale`.
Content: `test_prefabs`, `test_model_import`, `test_ball_skin`, `test_ball_start`, `test_settings`.
Project/install/undo: `test_hbeditor`, `test_autosave`.
