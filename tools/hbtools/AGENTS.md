# Guide: `hbtools` (file formats, importers, mesh building)

Plain Python + numpy/Pillow, with no Qt and no imports from `hbeditor`. Git rules and setup: root `AGENTS.md`, `HANDOFF.md`.

## File formats
| File | Purpose | Spec |
|---|---|---|
| `dat.py` | Read/write `levelN.dat` and `common.dat` (GameExchange 2 scene graph) | `docs/format-dat.md` |
| `scene.py` | `.enc` stage scripts: codec, command table, validator, `FIELDS` | `docs/format-scene.md` |
| `misc.py` | `.bwl`, `.rec`, `.fnt`, `.db`, GX text (`.gaf` etc.) | `docs/format-misc.md` |
| `export.py` / `survey.py` | Pack → GLB / inventory of placeable nodes | |
| `exe_patch.py` | Optional, reversible, combinable game-exe patches (seamless camera, XInput controller). Stand-alone Windows patchers: `tools/patcher/` (regenerate `patch_data.h` after a change) | in-game tests 18, 19 |

The specs are long: grep them for the field or command you need. `tools/re/` has the exe-inspection scripts.

- **Round trips are byte-identical** for every retail file. Keep them that way, and preserve fields whose meaning is unknown.
- Read all level packs with the **same** common `Pack` object. The writer's back-references depend on object identity.
- Resources get IDs on first write. Nodes can share a `Mesh`. Packs may grow past their shipped size.
- The dataclasses have bounded reprs on purpose, because default ones used many GB. Don't remove them.
- Scripts: keep the terminal `0xFF` byte, any space before it, and the original line endings.

## Importers and mesh building
| File | Purpose |
|---|---|
| `importers.py` | OBJ, glTF/GLB, STL, PLY → `Model`; `oriented`, `cleaned`, `split`, `pack_model`; GLB/OBJ writers |
| `import_fbx.py`, `import_dae.py` | Binary FBX, COLLADA → `Model` |
| `build.py` | New `Mesh`/`Node` objects, primitives, `transformed_mesh` |
| `reference.py` | Ball + ten pins to model against |

- `Model` faces are counter-clockwise with V pointing down. The **engine's are clockwise**; `build_mesh` flips them.
- Big meshes must be split to the retail maxima (`importers.MESH_*`: 1,500 polygons / 1,800 positions / 5,000 UVs).
  A 15k-polygon mesh drew garbage in-game. Mesh nodes can't have children, so the parts go under a group node.
- Packed models are npz without pickles, in game units, with the base centre at the origin. Saved projects contain
  them, so `unpack_model` must keep reading old ones.
- Shape UVs are in world units (`TILE = 2.0`).
- Collision: bit 0 of `Node.flags_after[1]` makes a node solid, and a cleared group disables its whole subtree.
  Don't store non-uniform scale in a node matrix: the engine keeps only rotation and translation, so bake it into the
  mesh. Exe traces: `docs/progress/collision-research.md` (long; grep it).

## Tests
Formats: `test_dat_roundtrip`, `test_scene_roundtrip`, `test_misc`, `test_prefabs_catalog`.
Models: `test_importers`, `test_build`, `test_model_import`, `test_bake_rotations`.
