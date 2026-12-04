# HANDOFF: start here

Goal: a **native desktop level editor (Python + PySide6)** for the original PC *HyperBowl Arcade Edition*
(2001, not the Unity port), so people can build and modify bowling stages. Any custom level is only a test.

If you're picking this up (new Claude session, Codex, or a human): read this file, then `docs/progress/*.md`,
then `git log --oneline`. Everything needed is in the repo. Game data is NOT committed (`research/` is gitignored)
and is re-creatable with the commands below.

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

## Status (updated 2026-12-03)
| Area | State | Doc |
|---|---|---|
| Prior-art search | Done: nothing exists; the format is IZware GameExchange 2 | `docs/prior-art.md` |
| Scene scripts `.enc` | **Done**: lossless codec, 45-command table, validator, field names (`scene.FIELDS`) | `docs/format-scene.md` |
| Misc formats (.bwl/.rec/GX text/.fnt/.db) | **Done**: round-trip; `.zip/.db` unused by the game | `docs/format-misc.md` |
| Geometry packs `levelN.dat` | **Done**: all 7 packs round-trip byte-identically, edit+reparse tested, glTF export validates (level1 = 181 nodes / 79 meshes / 16 textures) | `docs/format-dat.md`, `docs/progress/dat.md` |
| Editor (PySide6) | Shell done (Codex). **Native level-geometry editing done**: each child of a loaded `levelN.dat` root is a transformable node (gizmo + inspector + undo), exported into `levelN.dat`, saved in `.hbproj` | `docs/progress/editor.md`, `editor/hbeditor/model/native_nodes.py` |
| In-game verification | Tests 1-8 PASS (8 partial): texture, timer, node transforms (pins keep physics), the editor's export/install/restore path, and duplicated nodes (render + collide), and the trackball_force setting | `docs/progress/ingame.md` |

## Key facts
- A stage = `Data/v5-<name>scene<N>.enc` (text XOR 0xFF) + `Data/levelN.dat` (+ `common.dat`).
- Six stage slots are hard-coded in the exe. Custom stages **replace** a slot. A 7th slot would need an exe patch.
- Scene numbers (from `declare_scene`): 0 common, 1 Classic/RegAlley, 2 Rome, 3 High Seas/Ship, 4 SF 2099, 5 Yosemite/Forest, 6 Tokyo. Note the script *filenames* use different digits (`v5-forestscene3`, `v5-shipscene4`, `v5-sanfranciscoscene5`); the packs follow the scene number (`level3.dat` Ship, `level4.dat` SF, `level5.dat` Forest).

## Next steps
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
- Branch `re/formats`. Commit whenever something works or every ~20-30 min (WIP is fine). Stage only your own paths.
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
