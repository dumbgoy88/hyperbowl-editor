# History (not required reading)

This is the old `HANDOFF.md`, kept as it stood on 2026-12-16. It is a record, not a to-do list: sections such as
"RESUME HERE" and "Next steps" describe work that has mostly been finished since. Search it when you need to know
why or when something was done. Current guidance is in [HANDOFF.md](../HANDOFF.md) and the component guides it lists.

---

# Old handoff

> **Agents:** read [AGENTS.md](../AGENTS.md) first. Two people push to `main`, and it sets the git rules.

Goal: a **native desktop level editor (Python + PySide6)** for the original PC *HyperBowl Arcade Edition*
(2001, not the Unity port), so people can build and modify bowling stages. Any custom level is only a test.

If you're picking this up (new Claude session, Codex, or a human): read this file, then `docs/progress/*.md`,
then `git log --oneline`. Everything needed is in the repo. Game data is NOT committed (`research/` is gitignored)
and is re-creatable with the commands below.

## Joining pieces exactly (2026-12-10)

Move supports V-drag vertex matching. L toggles local Move and Scale handles. P places a session-only pivot,
with V for vertex placement. The rotation increment beside Grid persists in QSettings. See the
[implementation and verification log](progress/qol-snap-pivot.md).

## Editor quick wins (2026-12-10)

View → Undo History navigates the document stack. Camera bookmarks are undoable project edits (slots 1–9).
Measure (M) uses unsnapped surface hits and the common.dat ball diameter, with a scale-reference fallback.
The Problems spawn advisory walks loaded level geometry with exported solidity rules, including the rocking
ship parent on High Seas. It measures from the ball centre in the authored pose. See
[the implementation and verification log](progress/qol-quick-wins.md).

## Portable Linux editor

Run `./tools/linux/build-appimage.sh` for the x86-64 AppImage. The pinned Python release, packager and runtime asset IDs are in that script. Wheel URLs and hashes are in `tools/linux/appimage-wheels.lock`. When adding a Qt module or plugin, update the build allowlists and check both X11 and Wayland. Verification details are in [the AppImage progress log](progress/appimage.md). Releases: pushing a `v*` tag runs `.github/workflows/appimage.yml` (build, offscreen smoke test, GitHub Release); manual runs upload an artifact only.

## Setup
```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt capstone pefile numpy pillow pytest
mkdir -p research/original research/decoded
D=~/Games/Hyperbowl/disc/HyperSrc/Data
cp $D/*.dat $D/*.enc ~/Games/Hyperbowl/compat/HyperBowl-unpacked/Hyperbowl_unpacked.exe research/original/
for f in research/original/*.enc; do PYTHONPATH=tools .venv/bin/python -m hbtools.scene decode "$f" > research/decoded/$(basename "$f" .enc).txt; done
HB_DATA=$D PYTHONPATH=tools .venv/bin/python -m pytest -q
PYTHONPATH=editor:tools .venv/bin/python -m hbeditor        # the editor
```
Game: `~/Games/Hyperbowl/play-hyperbowl.sh` (Wine). Installed data that the game actually reads:
`~/Games/Hyperbowl/prefix/drive_c/Hyper Entertainment/HyperBowl Arcade Edition/Data/`. **Back it up before writing.**

## Session 2026-12-04/05: editor features (newest first)
Everything is committed on `main` and pushed; tests: 125 passed, 1 skipped
(`HB_DATA=~/Games/Hyperbowl/disc/HyperSrc/Data PYTHONPATH=editor:tools QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`).
In-game results are logged as tests 10-16 in `docs/progress/ingame.md`.

| Feature | Where | Notes |
|---|---|---|
| Model import | `hbtools/importers.py` (+ `import_fbx.py`, `import_dae.py`), `native_nodes.NodeImport/import_node`, `views/model_import.py` | OBJ/MTL, glTF/GLB, binary FBX, COLLADA, STL, PLY → `importers.Model` (CCW, v down). Dialog: units (1 game unit ≈ 10 in, `importers.UNITS`), up axis, flip, self-lighting, preview beside a real pin + ball. Stored in the project as `pack_model` bytes (npz, no pickles), already in game units with the base centre at the origin. Materials = copies of a level template (`material_templates`: typical emission, square, full mips) showing the picture × colour; emission raised to `glow` (default 0.4, test 15: 0 renders black). Models are split into retail-sized meshes (`importers.MESH_*`: ≤1,500 polygons / 1,800 positions / 5,000 UVs) under a copied retail group (mesh nodes can't have children): one 15k-polygon mesh drew garbage and wasn't solid in-game (test 16). |
| Scale reference | `hbtools/reference.py`, File → Export Scale Reference | The game's `ball_c` + ten `real_pin` (high LOD) as GLB/OBJ, pins on y=0, head pin at origin, ball at z=+3; look-alikes when no game files are open. |
| Rotated collision geometry | `native_nodes.bake_rotations`, `hbtools.build.transformed_mesh` | Export bakes static mesh transforms so ball contacts use the slope’s world normal. See `docs/progress/collision-research.md`. |
| Texture picker | `views/texture_picker.py`, `model/texture_library.py` | Game textures from this lane, common.dat and every other lane, plus `~/Games/Hyperbowl/Textures` (created on first use; `install.sh` makes it) and folders added in the picker (QSettings `textures/folders`). This lane's material → used directly; anything else → PNG picture. Used by shapes and Ball Skin. |
| Per-shape pictures | `NodePrimitive.picture/stretch`, `native_nodes.own_material` | A shape's picture goes into a private deep copy of its material named `<shape>_picture`; `stretch` = UVs once per face. Note: `animate_uvs` scrolls materials **by name**, so a picture copy of a scrolling texture (e.g. `a_water`) doesn't scroll; use the lane material itself. |
| Shape textures tile | `hbtools/build.py` (`TILE = 2.0`) | UVs in world units; scaling a shape folds into its size (`Document.set_node_edits`); duplicates of shapes are independent `NodePrimitive`s (`Document.copy_entry`). By Codex + me. |
| Ball start | `model/native_anims.py`, `backend.retarget_animations` | Each lane's fly-through GAF (`anim_load <lane>_start`) holds `real_ball` in every frame; export rewrites **held** tracks of moved nodes and eases the camera (frame 0 unchanged → last frame shifted). Verified in-game (tests 12-13). A raised start drops onto whatever is below (physics). |
| Solid toggle | `native_nodes.apply_solidity/is_solid`, `Project.solidity` | Bit 0 of `Node.flags_after[1]` gates the collision octree; a cleared group prunes its subtree. Exe trace by Codex in `docs/progress/collision-research.md`; verified in-game (test 11). |
| Ball skins | `model/ball_skin.py`, `views/ball_skin.py`, `Project.ball_skin` | Spherical UVs on the six player balls in common.dat (once/twice around, turn angle from the finger holes), emission zeroed. Exports common.dat (30,817,759 bytes; loads fine). Verified in-game (test 10). |
| Empty points | `NativeMeshes.node_kind`, `GLViewport.visible_items` | Nodes with no geometry/stand-in (e.g. Classic's `reg-light`/`light-green`, leftovers: the lane's lights come from `RegAlley_Bowling.lgt`) are labelled `(empty)` and hidden unless selected or View → Show Empty Points. `real_ball` draws the player's ball (`PLAYER_BALL = "ball_c"`). |
| Mouse scaling, copy/paste | `viewport/gizmo.py` (`UNIFORM`, `PLANES`), `GLViewport.start_modal_scale`, `Document.paste_nodes` | Multiplicative handles, centre square, plane handles, keyboard S (X/Y/Z, Shift+X/Y/Z), Ctrl+C/V at the mouse as one undo macro. |
| Maps | `Workflow.new_blank` (`BLANK_KEEP`), `open_stage`, `open_project` (`lane_index`, `DAT_TO_SCRIPT`) | Starts on a blank Classic; Ctrl+N blank, Ctrl+Shift+N from lane, Ctrl+O projects or lane files. |
| Crash fixes | `Inspector.replace_panel`, Codex sweep (outliner/prefabs deferred rebuilds) | Panels were deleted while their own widget handled a key/click. |
| App menu | `~/.local/share/applications/hyperbowl{,-editor}.desktop` | Created by hand this session (install.sh does it on fresh installs). |

Open items: ball spawn high up needs a platform; the in-game effect of scaling/moving empty points is untested;
`level_materials` still ignores prefab materials for the old shared "Replace texture" section.

Testing notes: a test that installs only levelN.dat + script still uses the user's installed `<lane>_start.gaf` (ball start/camera): install the original GAF too (test 16). Check the game isn't running with `ps -eo comm | grep -E "^(gamescope|wine)"` (pgrep matches
its own command line), and after a test restore only the backup that test created. Launch the editor in its
own scope (`systemd-run --user --scope ... ./run-editor.sh`) so it outlives the agent session.

## Usability round (2026-12-04)
See `docs/progress/editor-usability.md` for the editor changes and backstop status.

Menu shortcuts: **New Blank Map** is Ctrl+N; **New Map from Lane…** is Ctrl+Shift+N; **Open** is Ctrl+O for projects or lane files. There is no **Open Game Stage** command.

## Status (updated 2026-12-05)
| Area | State | Doc |
|---|---|---|
| Prior-art search | Done: nothing exists; the format is IZware GameExchange 2 | `docs/prior-art.md` |
| Scene scripts `.enc` | **Done**: lossless codec, 45-command table, validator, field names (`scene.FIELDS`) | `docs/format-scene.md` |
| Misc formats (.bwl/.rec/GX text/.fnt/.db) | **Done**: round-trip; `.zip/.db` unused by the game | `docs/format-misc.md` |
| Geometry packs `levelN.dat` | **Done**: all 7 packs round-trip byte-identically, edit+reparse tested, glTF export validates (level1 = 181 nodes / 79 meshes / 16 textures) | `docs/format-dat.md`, `docs/progress/dat.md` |
| Editor (PySide6) | Shell done (Codex). **Native level-geometry editing done**: each child of a loaded `levelN.dat` root is a transformable node (gizmo + inspector + undo), exported into `levelN.dat`, saved in `.hbproj` | `docs/progress/editor.md`, `editor/hbeditor/model/native_nodes.py` |
| In-game verification | Tests 1-13 (8 partial; 9 prefabs solid; 10 ball skin; 11 solid toggle; 12-13 ball start): texture, timer, node transforms (pins keep physics), the editor's export/install/restore path, and duplicated nodes (render + collide), and the trackball_force setting | `docs/progress/ingame.md` |

## Key facts
- A stage = `Data/v5-<name>scene<N>.enc` (text XOR 0xFF) + `Data/levelN.dat` (+ `common.dat`).
- Six stage slots are hard-coded in the exe. Custom stages **replace** a slot. A 7th slot would need an exe patch.
- Scene numbers (from `declare_scene`): 0 common, 1 Classic/RegAlley, 2 Rome, 3 High Seas/Ship, 4 SF 2099, 5 Yosemite/Forest, 6 Tokyo. Note the script *filenames* use different digits (`v5-forestscene3`, `v5-shipscene4`, `v5-sanfranciscoscene5`); the packs follow the scene number (`level3.dat` Ship, `level4.dat` SF, `level5.dat` Forest).

## QoL + prefabs (2026-12-04)
- **Prefabs** (`model/native_nodes.NodePrefab`, `views/prefabs.py`, catalog `editor/hbeditor/data/prefabs.json` by Codex,
  `tools/hbtools/survey.py`): a node subtree from any pack (scene 0 = common.dat) is cloned into the stage; foreign
  meshes/materials/textures are deep-copied once per source pack (memo seeded with common.dat resources so those stay
  shared). Source packs: `native_scene.PackSources` (all packs parsed with the SAME common Pack object; identity matters
  for the writer's back-references). `position` = bottom centre of the source bounds. Stored in `Project.node_copies`.
- **Thumbnails**: `model/thumbnails.py`, QPainter painter's algorithm with affine texture brushes and back-face culling,
  cached in `~/.cache/hyperbowl-editor/thumbnails` (bump `VERSION` when the look changes).
- **Removed geometry**: `Project.removed_nodes` (paths); export strips meshes after edits (`remove_geometry`). Delete on an
  original node does this; the viewport hides them, the Outliner strikes them out, Properties restores.
- **Helpers**: `viewport/raycast.py` (CPU ray casts: surface drops, Drop to Floor), `Document.duplicate_array`,
  `move_nodes`, `reset_transform`, grid size (`GLViewport.set_grid`, snap step), back-face culling (`Renderer.cull`;
  GL_CCW front faces in the editor's frame), Codex: view presets, hide/isolate, Outliner filter, autosave/recovery.
- In-game test 9 (see `docs/progress/ingame.md`).

## RESUME HERE (session ended 2026-12-03 ~22:30 EST)

State: everything committed on `main`, the working tree is clean, the installed game Data is pristine (verified with
`cmp` against `research/original/`), and no editor, game or watchdog process is running.
Before working: start `tools/watchdog.py --min-available 6` in the background, and run tests under the
`systemd-run ... MemoryMax=3G` cap (see Resource safety). Suite: 50 passed, 1 skipped (GL).

Do next, in order:
1. **Redo in-game test 8 clearly.** Same as `docs/progress/ingame.md` test 8, but give the ramp a contrasting
   level material (e.g. `a_grass_reg_v1v1`, green) and capture a burst right after `gametest.py roll 45 -30`.
   Pass = the ball visibly climbs the ramp. Restore with `io.install.restore_files`, then `cmp`.
2. **M2: new materials/textures** in `tools/hbtools/build.py`: `make_material(template, name, rgba|color)`. Clone a
   retail level `Material` + its `Texture` (keeps unknown legacy fields), set the name, `Texture.replace_mipmaps` with a
   power-of-two ≤256 RGBA image plus mips. New resources get IDs automatically on first write (the writer's `ref`).
3. **M4: importers** (no heavy deps, numpy + Pillow): `tools/hbtools/importers.py` with `load_obj` (v/vt/vn/f/usemtl,
   MTL `map_Kd`/`Kd`) and `load_gltf` (.gltf/.glb, accessors, node transforms, `baseColorTexture`/`baseColorFactor`).
   Output: positions, CCW faces, per-corner UVs/normals, per-face material index, materials (name, RGBA image or
   colour). Up-axis + scale options. One mesh with per-face materials if it fits u16, else split into several object
   nodes under a cloned retail GROUP node.
   Editor: a `NodeImport` entry in the same ordered `Project.node_copies` list as `NodeCopy`/`NodePrimitive`
   (apply in `native_nodes.apply_copies`, serialize in `io/project.py` with the source bytes base64-embedded).
   Menu: File → Import model….
   Test asset without Blender: export a real textured node with `python -m hbtools.dat export` (e.g. Tokyo's
   `tokyo_tower` from level6.dat) to GLB, then import it into Classic. Verify in-game (render + collide).
4. Codex (usage resets 00:36 EST): engine limits from the exe (far clip / draw distance, coordinate clamps, octree
   limits), plan Part 1 step 4. Use `gpt-6.2-sol` high. Brief it to commit often and log to `docs/progress/limits.md`.
   Re-arm the Codex usage watcher (it stops tasks at 98% of the 5 h window; the script was in the old session's
   scratchpad. Recreate it: parse `rate_limits.primary.used_percent` from the newest `~/.codex/sessions/**/*.jsonl`).

## Player install (2026-12-03)
`install.sh` (repo root) installs the game for Linux users: archive.org ISO + Raymonf's exe (SHA-256 pinned), extracted
to `~/Games/Hyperbowl`, Wine prefix via `tools/linux/play-hyperbowl.sh --install-only`, menu entries, editor venv via
`run-editor.sh --setup-only`. Tested end to end into a throwaway folder: gamescope fullscreen and `HB_WINDOWED=1` both
boot to the attract screen. `run-editor.sh` bootstraps `.venv` and exports `HB_GAME_ROOT` (read by `views/workflow.py`).
The repo is PUBLIC: never commit game files (ISO, Data, exe, screenshots of raw assets beyond docs/images/editor.jpg).

## Next steps (history)
0. Roadmap for imports/geometry: `docs/PLAN-models-geometry.md` (reviewed). Done: grid, M1 mesh writer (`hbtools/build.py`),
   in-game cube (test 7), primitives in the Add menu (`NodePrimitive`, test 8 partial). Next: redo test 8 clearly, then M4 glTF/OBJ import.
1. Assets dock (native): lists level + common.dat roots (digits = scoreboard numerals). Placing new models into native
   stages is not supported yet (see 3).
2. ~~Deeper node editing~~ done: "Expand into parts" (inspector) replaces a node with its children (e.g. single pins).
   Geometry-less nodes draw script-placed models (placement -> object -> load -> common.dat root), e.g. real pins.
3. ~~Adding geometry~~ done by duplication: Ctrl+D on a level node deep-copies it into the same parent with shared
   meshes. It renders and collides in-game (tests 4-5). Delete removes duplicates only. Still open: placing models
   from *other* packs/common.dat, deleting original geometry (scripts reference node names), and brand-new meshes.
4. ~~Texture replacement UI~~ done: inspector Textures section (Replace…/Revert), level-owned materials only.
5. ~~Game objects in the inspector~~ done (`model/objects.py`): one view per object (object/placement/physics/behaviour
   lines), Class dropdown, model-index resolution, friendly labels (`schema.LABELS`), Show in viewport (`Document.reveal_object`).
6. ~~Stage Settings dock~~ done (`model/settings.py`, `views/settings.py`): labelled `parameter`s with common inheritance,
   plus `scene_physics`. Verified in-game: `bowl_time`, `trackball_force`. The others are still marked `*` (inferred).

## Conventions
- Branch `main` (GitHub: dumbgoy88/hyperbowl-editor, public; never commit game files). Commit whenever something works or every ~20-30 min (WIP is fine). Stage only your own paths.
- Each delegated task keeps a running log at `docs/progress/<task>.md`: done / in progress / next / gotchas.
- Commit trailers: `Co-Authored-By: Codex <noreply@openai.com>` or `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Source-file rule
The editor always builds from **pre-editor originals**. `model/pristine.py`: if Install & Play replaced a Data file,
`native_scene.find_file` returns the copy from the earliest still-active backup instead (backup roots are registered
by `views/workflow.py`). Without this, re-opening the installed folder would bake old edits in twice.

## Resource safety (after an OOM on 2026-12-03)
- Start `python tools/watchdog.py --min-available 6` in the background before working. It SIGKILLs the largest
  venv-python/pytest/wine/gamescope process if MemAvailable drops below 6 GB, and logs to `research/watchdog.log`.
- Run tests and heavy scripts under a cap: `systemd-run --user --scope -q -p MemoryMax=3G -p MemorySwapMax=0 <cmd>`.
- Never `assert big_bytes == other_bytes` or let pytest repr a `hbtools.dat` object graph. Compare digests.
  (`dat.py` now has bounded reprs, because the default dataclass repr of a Node consumed many GB.)
