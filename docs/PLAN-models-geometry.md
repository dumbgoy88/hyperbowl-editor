# Plan: world-scale grid, model import, geometry editing

Status: **reviewed 2026-12-03**, decisions below. Nothing here is built yet. Each milestone ends with an in-game check
through `tools/gametest.py`, commits along the way, and an update to `HANDOFF.md`.

## What we know (measured, not guessed)

| Fact | Value | Source |
|---|---|---|
| Editor grid today | fixed 80 × 80 units, 1-unit spacing | `viewport/renderer.py: grid()` |
| Largest stage extents (incl. sky) | Classic ±1922 (3845 across), Rome 3447 × 2557, High Seas 2775 × 2818, Tokyo 1107 × 992 | measured from all six `levelN.dat` |
| Heaviest stage | Tokyo: 21,023 vertices / 35,742 triangles. SF 2099: 12,910 / 22,624 | same |
| Editor camera far plane | 10,000 units | `viewport/camera.py` |
| Mesh vertex indices | `u16`, so **≤ 65,535 positions per mesh** (and per UV/normal array) | `docs/format-dat.md` |
| Textures | RGBA8888, **1–256 px per side**, mip chain | `dat.py` reader limits |
| Faces | clockwise polygon loops with face normal, plane constant, flags (0/1, unknown), material ref, per-corner position/UV/normal/colour | spec |
| New nodes in a pack | render **and collide** in-game | in-game test 4 |
| Collision | built at runtime from loaded geometry (`static_octree` / `flipper_octree` in the script); nothing is serialized | spec |

Unknown, to be measured from the exe: the game's far clip (draw distance), any hard coordinate or octree limits,
and the meaning of the polygon flags and the corner's spare `u16`.

---

## Part 1: world-scale grid (small, do first). **Done 2026-12-03** (step 4, engine limits, still open)

**Goal:** the grid covers the whole playable world of any stage, up to whatever the engine can actually draw.

1. **Adaptive multi-level grid.** Minor lines at 1, 10, 100 and 1000 units, each fading in or out with camera
   distance (as in Blender or Unity), so it reads well both at pin scale and across a whole stage. Coloured X/Z
   axis lines. Drawn with a shader on a large quad, not thousands of line vertices, so size costs nothing.
2. **Size the grid from data.** By default it extends to the larger of the open stage's bounds (rounded up) and the
   engine limit from step 4. Optional "stage bounds" box overlay so the playable area is visible.
3. **Camera range.** Scale near/far to the scene (near ~0.05 at pin scale, far ≥ 2× the stage diagonal), and make
   zoom and fly speed proportional to distance, so crossing Tokyo or Classic's sky dome doesn't take forever.
4. **Engine limits (research, Codex-friendly).** Find the game's projection setup and far plane in the exe, any
   coordinate clamps, and octree depth or triangle limits. Show the far limit as a faint ring or box and warn
   (Problems panel) when geometry is placed beyond it.

*Acceptance:* every shipped stage, Tokyo included, sits fully on the grid. Grid spacing stays readable from 1 to
4000 units. Moving geometry outside the engine's draw distance raises a warning.

---

## Part 2: model import

**Goal:** File → *Import model…* brings in a glTF/GLB or OBJ from Blender (or anywhere else) as a new level node
that you can move, duplicate, retexture and play on, with collision.

### M1: mesh writer for new geometry (format core). **Done** (`tools/hbtools/build.py`)
- Build `hbtools.dat.Mesh` from triangles or quads: `f32` positions, quantized UV and normal blobs (min/max header
  + `u16`), clockwise loops, face normal + plane constant, flags = 0, corner colour `0xFFFFFFFF`, AABB + radius.
- Split meshes over 65,535 positions automatically. Weld duplicate vertices. Drop degenerate faces.
- Tests: synthetic cube/sphere round-trip; parse → GLB export → compare against the source model.
- **First retire the two unknowns** (polygon `flags`, the corner's spare `u16`): statistics over all retail faces
  plus the loader code (`0x44B6A0`). Copy the retail majority values until understood.

### M2: materials and textures for imported models
- New `Material` + `Texture` resources. Clone the legacy fields from a known-good retail material. Resize images to
  a power of two ≤ 256 and build mips. Raw codec first (LZSS later, to save space).
- Untextured materials use the model's base colour.

### M3: in-game proof (the gate for everything after). **Step 1 passed** (test 7: new textured cube renders + collides)
1. A 1-unit cube on Classic's lane: it renders, the ball collides with it, no crash.
2. A real model (~2–5k triangles, textured) on a few stages.
3. A stress test approaching Tokyo's 36k triangles to find a practical per-stage budget. The Problems panel then
   warns when a stage exceeds it.

### M4: editor UI
- *Import model…*: glTF/GLB (preferred, keeps materials/UVs), OBJ + MTL. FBX via "convert in Blender" guidance.
- Import options: scale, up-axis (Y-up vs Z-up), merge into one node vs keep the hierarchy, and collision on/off
  (see M5). Shown as a preview in the viewport before confirming.
- The import becomes a new node under the stage's level root, like a duplicate, so every existing tool (gizmo,
  expand, duplicate, texture replace, undo) works on it.
- `.hbproj` stores imported models (embedded, like textures), so projects stay self-contained.
- A **model library** panel lists imported models for reuse across stages.

### M5: collision control
- Default: imported geometry collides (proven to work for duplicated nodes).
- Research a "decorative, no collision" option (separate root that isn't in the scene's octree, or an
  `object_is_not_solid` / `collision_flags` path), then verify in-game.
- Optional separate low-poly collision mesh, as the retail packs do (`real_pin_collision`).

*Acceptance:* a textured model made in Blender goes in through the UI, shows in the editor and in-game, collides,
survives save/reopen and Install & Play / Restore.

---

## Part 3: geometry editing (later, phased)

**Recommendation:** do the cheap, high-value path first, then build in-editor modeling incrementally.

### G0: "Edit in Blender" round trip (first)
- Right-click a node → *Edit in Blender*: export it as GLB (the exporter already exists), open Blender, watch the
  file, and re-import on save, replacing that node's geometry. Gives full modeling power for little effort.
- Requires M1–M4. Shared meshes get a *Make unique* step first, so editing one tower doesn't change every copy.

### G1: component editing in the viewport
- Select mode toggle: object / vertex / edge / face. Move, rotate and scale selected components with the existing
  gizmo. Delete faces, flip normals, merge vertices.
- Bounds, radius, face planes and normals recompute automatically. Undoable.

### G2: building blocks
- Primitives (box, plane, ramp, cylinder, arch) sized in world units, plus extrude face, inset, split edge and
  subdivide. Enough to block out lanes, ramps, walls and obstacles inside the editor.

### G3: surfaces
- UV tools: planar/box projection, scale/offset/rotate, and per-face material assignment.
- Vertex-colour painting (corners already carry ARGB colours).

### G4: lane-aware helpers (bowling-specific)
- Templates: straight lane with gutters, ramp, banked turn, pin deck. Snap to the lane surface. A preview of the
  ball path and gutter trigger zones (with the Stage Settings `gutter_x/y`, `miss_z`) so new layouts stay playable.

*Acceptance per phase:* the edited geometry plays in-game with correct collision, and undo/save/reopen are lossless.

---

## Order, size, and who does what

| # | Work | Size | Owner (suggested) |
|---|---|---|---|
| 1 | Adaptive grid, camera scaling, bounds overlay | S | Claude |
| 2 | Engine limits from the exe (far clip, octree, coords) | M | Codex `gpt-6.2-sol` high |
| 3 | M1 mesh writer + unknown face fields | M | Codex `gpt-6.2-sol` xhigh (format RE) |
| 4 | M2 materials/textures for imports | S | Codex `gpt-6.2-astra` high |
| 5 | M3 in-game proof (cube, real model, budget) | S | Claude (game harness) |
| 6 | M4 import UI, model library, `.hbproj` storage | M | Claude, or Codex astra for the dialog |
| 7 | M5 collision control research + test | M | Codex sol high, then Claude in-game |
| 8 | G0 Edit-in-Blender round trip + Make unique | M | Claude |
| 9 | G1 component editing | L | split between both |
| 10 | G2–G4 | L each | later |

Items 1, 2 and 3 can run in parallel. Item 5 gates 6 and 7. Codex tasks get small, separately committed
milestones, `docs/progress/<task>.md` logs, and the usage watcher (stops Codex at 98%).

## Decisions (user review, 2026-12-03)

- Formats: glTF/GLB + OBJ (open, exported by every tool). No direct FBX.
- The user doesn't know Blender yet. Hence **primitives come before file import**, and the Blender round trip after.
- Collision: imported and built geometry is **solid by default**. The decorative toggle comes once it's verified in-game.
- Textures: downscale to ≤ 256 px.
- **Order:** grid → shared mesh core (M1 writer, M2 materials, M3 in-game cube made as an editor primitive) →
  **G2-lite primitives** (box, ramp, plane, cylinder with sizing handles). **Done 2026-12-03**: Add menu, Shape section; tests 7-8 → M4 glTF/OBJ import + model library →
  G0 Edit in Blender → G1 component editing → G3/G4.

## Questions for you (answered above)

1. **Formats:** is glTF/GLB + OBJ enough, or do you need FBX directly?
2. **Blender:** do you use it? If yes, G0 (Edit in Blender) is the fastest route to real geometry editing.
3. **Collision default for imports:** solid (proven) or decorative?
4. **Texture size:** OK to downscale imported textures to ≤ 256 px (an engine limit), or should I research whether
   the engine accepts larger ones?
5. **Priority after the grid:** model import first (as above), or in-editor primitives first?
