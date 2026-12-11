# Editor quality-of-life roadmap

Features that good level editors have and this one doesn't yet. The list was brainstormed on 2026-12-10 by Claude
and Codex working separately; *both* marks an idea we each came up with. Effort: **S** about a day, **M** a few
days, **L** a week or more. Status is kept up to date as work lands.

Already done: grid snapping, Drop to Floor, surface placement, multi-select (viewport and Outliner), copy/paste,
Duplicate and Duplicate Array, hide/isolate, frame selection, top/front/side presets, autosave and crash recovery,
**adjustable fly speed** (toolbar **Fly** box, wheel while flying, Shift ×3 / Ctrl ×¼; 2026-12-10).

## Order of work

1. **Quick wins (in progress):** ruler and grade gauge · camera bookmarks · undo history panel · spawn check.
2. **Joining pieces exactly (next):** vertex snap · local axes and a movable pivot.
3. **Spline track and rail tool**, starting with one S-bend tested in the real game (see the risks below).
4. The rest, roughly by payoff per effort.

## Building

| Idea | What it does | Effort | Status |
|---|---|---|---|
| **Spline track/rail tool** (both) | Click control points; set width and banking at each. A deck, rail, half-pipe or tube is built along the curve, which stays editable in the project and is baked to game meshes (split to retail sizes, rotation baked) on install. | L | Planned |
| Props along a path | Spread lamps, posts or bumpers evenly along a curve, facing along it. | M (needs splines) | Planned |
| Snap-together track kit | Straight, curve, bank, jump and loop pieces that join end to end, Trackmania style. | M | Idea |
| More shapes | Stairs, arch, wedge, half-pipe, torus, each with settings. | S | Idea |
| Mirror across the lane centreline | Build one side of the lane, mirror it to the other. | S–M | Idea |
| Scatter brush | Paint trees or rocks onto a surface with random turn and size. | M | Idea |
| Per-face texture alignment | Rotate or offset a texture on one face, e.g. lane arrows that follow a turn. | M | Idea |
| Cut holes (simple CSG) | Cut a window or tunnel through a box. | L | Idea |
| Terrain patch | Hills and dips with a sculpt brush (Yosemite style). | L | Idea |

## Placing and selecting

| Idea | What it does | Effort | Status |
|---|---|---|---|
| **Ruler and grade gauge** (both) | Click two points: distance, rise, slope, and clearance in ball widths ("1.2 balls wide"). | S | In progress |
| **Vertex snap** (both) | Snap a ramp's corner exactly onto a platform's edge. | M | Next |
| **Local axes and movable pivot** (both) | Move along a piece's own axes; rotate around a chosen hinge point, e.g. a ramp's entry edge. | M | Next |
| Rotation snap angle setting | Choose the rotation snap step (currently fixed at 15°). | S | Next (with pivot) |
| Box select, select similar, select by name (both) | Drag a rectangle; select everything with the same model or material. | M | Idea |
| Align and distribute | Line up selected items or space them evenly. | S | Idea |
| Named selection sets (both) | Save selections like "slalom posts" and recall them. | S–M | Idea |
| Lockable layers (both) | Lock the original lane so clicks don't grab it, while it stays visible. | M | Idea |

## Seeing what the ball will hit

| Idea | What it does | Effort | Status |
|---|---|---|---|
| **Camera bookmarks** (both) | Save views like "approach" or "pin deck" and recall them with a key. | S | In progress |
| Collision view (both) | Colour solid and non-solid surfaces, including a parent that turns collision off for a whole group. | M | Idea |
| True top/side views | Top, front and side without perspective, for exact alignment. | M | Idea |
| Opening-shot preview (both) | See the player's starting view in an 800×600 frame. | M | Idea |
| Ball path preview | Simulate a roll in the editor. | L (may not match the game's physics) | Idea |

## Testing, safety and workflow

| Idea | What it does | Effort | Status |
|---|---|---|---|
| **Spawn check** (both) | Before launching: is there solid ground under the ball start, and how far down? Shown in the Problems list; click to select. | S | In progress |
| **Undo history panel** | Click any earlier step to go back to it. | S | In progress |
| Play from here | Test a late jump without bowling the whole lane first. | M | Idea |
| Quick re-install key (F5) | Reinstall and relaunch in one key press. | M | Idea |
| Size report (both) | Triangle and mesh counts, biggest pieces first. Retail sizes are a guide; the real limits aren't known yet. | M | Idea |
| Saved obstacle kits | Save a group (gate, chicane) and reuse it on any lane. | M | Idea |
| Searchable command list | Type to find any action (Blender F3). | S | Idea |
| Custom shortcuts | Rebind keys, with Blender/Unity/Hammer presets. | M | Idea |
| Recent and favourite textures/prefabs | Quick access to what you use most. | S | Idea |
| Shareable lane packs | Export a lane with its assets as one file; import other people's. | M | Idea |

## Risks the game decides

- **Spline seams:** split imported meshes draw and hold the ball, but nobody has checked how smoothly the ball
  crosses triangle and chunk boundaries in a tight banked turn. Prove it with one S-bend whose steepest part
  crosses a chunk boundary, rolled both ways in the game.
- **Opening-shot framing:** compare against a real 800×600 screenshot before claiming accuracy.
- **Whole-stage budgets:** show measured counts first; thresholds need in-game evidence.
