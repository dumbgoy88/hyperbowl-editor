# HANDOFF: start here

Goal: a **native desktop level editor (Python + PySide6)** for the original PC *HyperBowl Arcade Edition*
(2001, not the Unity port), so people can build and modify bowling stages. Any custom level is only a test.

Git rules are in [AGENTS.md](AGENTS.md); undoing things is in [docs/ROLLBACK.md](docs/ROLLBACK.md). For the humans:
[docs/WORKING-WITH-CLAUDE.md](docs/WORKING-WITH-CLAUDE.md). **Read only the guide for the part you're working on.** Open other guides,
logs and specs when the task leads there. Don't read all of `docs/` up front.

## Components

| Working on | Code | Guide |
|---|---|---|
| Game file formats; model importers; mesh building | `tools/hbtools/` | [tools/hbtools/AGENTS.md](tools/hbtools/AGENTS.md) |
| Project data, level edits, export, undo, save, install | `editor/hbeditor/{model,commands,io}/` | [editor/hbeditor/model/AGENTS.md](editor/hbeditor/model/AGENTS.md) |
| 3D view: camera, drawing, picking, gizmos | `editor/hbeditor/viewport/` | [editor/hbeditor/viewport/AGENTS.md](editor/hbeditor/viewport/AGENTS.md) |
| Docks, dialogs, menus, shortcuts | `editor/hbeditor/views/` | [editor/hbeditor/views/AGENTS.md](editor/hbeditor/views/AGENTS.md) |
| Testing in the real game; installer; AppImage; releases | `tools/gametest.py`, `install.sh`, `run-editor.sh`, `tools/linux/` | [docs/ingame-and-packaging.md](docs/ingame-and-packaging.md) |

Dependencies run one way: `views` → `viewport` → `commands` → `model` / `io` → `hbtools`. (Two small exceptions:
`model/spawn.py` uses `viewport/raycast.py`, and `io/project.py` uses `viewport/camera.py`.) A feature that crosses
components needs each guide it touches. The model guide has a checklist for adding one.

## Setup
```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt capstone pefile numpy pillow pytest pytest-xdist unicorn
mkdir -p research/original research/decoded          # gitignored; only needed for format work
D=~/Games/Hyperbowl/disc/HyperSrc/Data
cp $D/*.dat $D/*.enc ~/Games/Hyperbowl/compat/HyperBowl-unpacked/Hyperbowl_unpacked.exe research/original/
for f in research/original/*.enc; do PYTHONPATH=tools .venv/bin/python -m hbtools.scene decode "$f" > research/decoded/$(basename "$f" .enc).txt; done
PYTHONPATH=editor:tools .venv/bin/python -m hbeditor        # the editor
```

## Tests
```sh
tools/test.sh [tests/test_x.py ...]     # parallel, off-screen, memory-capped; everything takes about 20 s
```
Each guide lists its tests. Run those while working, and the full suite before pushing. Tests that
need game files use `HB_DATA`, which `tests/conftest.py` sets to the disc copy above when it exists.

## Key facts
- A stage = `Data/v5-<name>scene<N>.enc` (text XOR 0xFF) + `Data/levelN.dat` (+ `common.dat`).
- Six stage slots are hard-coded in the exe, so custom stages **replace** one. A 7th would need an exe patch.
- Scene numbers (from `declare_scene`): 0 common, 1 Classic/RegAlley, 2 Rome, 3 High Seas/Ship, 4 SF 2099,
  5 Yosemite/Forest, 6 Tokyo. Packs follow them (`level3.dat` = Ship). Script *filenames* don't:
  `v5-forestscene3`, `v5-shipscene4`, `v5-sanfranciscoscene5`.
- 1 game unit ≈ 10 inches. Y is up.

## Safety
- **The repo is public: never commit game files** (ISO, Data, exe, raw assets).
- The game reads `~/Games/Hyperbowl/prefix/drive_c/Hyper Entertainment/HyperBowl Arcade Edition/Data/`. Back it up
  before writing, and follow the in-game guide: the user's own level may be installed there.
- Memory: this work once ran the machine out of memory. Run tests with `tools/test.sh` (capped at 6 GB) and heavy
  scripts under `systemd-run --user --scope -p MemoryMax=3G -p MemorySwapMax=0`, and run
  `python tools/watchdog.py --min-available 6` in the background for heavy or in-game work. It kills the largest
  venv-python/pytest/wine/gamescope process below 6 GB free.
- Never `assert big_bytes == other_bytes` or let pytest print a `hbtools.dat` object graph. Compare digests.

## Where to write things down
- A lasting fact, rule or gotcha → the component's guide. Keep guides short: replace stale lines, don't append diaries.
- How a task went and what was verified → `docs/progress/<task>.md`. In-game results → `docs/progress/ingame.md`.
  Those logs are history, so treat any "Next" or "In progress" section in them as out of date.
- Plans and open ideas → [docs/PLAN-editor-qol.md](docs/PLAN-editor-qol.md) (current roadmap; next is the spline
  track tool) and [docs/PLAN-models-geometry.md](docs/PLAN-models-geometry.md).
- User-visible milestones → README "Latest updates". Older session notes are in [docs/history.md](docs/history.md).
- Commit trailer: name the agent that did the work, e.g. `Co-Authored-By: Codex <noreply@openai.com>` or
  `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
