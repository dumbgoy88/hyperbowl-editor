# Level geometry collision in HyperBowl Arcade Edition

## Editor recipe

Octree-backed scene geometry is **solid when bit 0 of `Node.flags_after[1]` is set**. This is the second of the five DAT bytes after the playback block. The loader maps that bit to mask `0x10` at runtime node offset `+0x0C`.

- **Non-solid.** Clear bit 0 of that byte. The common solid flag sequence `01 01 00 00 01` becomes `01 00 00 00 01`.
- **Solid.** Set bit 0 of that byte. The node needs a mesh or eligible descendants, and it must be reached from the root used to build the relevant octree. Each intervening group must also have the bit set.
- A group with the bit cleared prunes its entire subtree from triangle collection. Toggling the group's own bit preserves existing child settings. Setting every descendant bit deliberately enables the entire subtree. Enabling a descendant under a disabled parent requires enabling the parent path, which also exposes any already-enabled siblings.
- Apply the edit before the scene builds its octree. Editing a node in memory after construction would require rebuilding the tree. The ordinary model draw path uses the visibility bit `0x08` at node `+0x0C` (`flags_after[0]`). Effects that consume the octree can also see the changed triangle list.

The minimal DAT edit with the existing writer is:

```python
flags = node.flags_after
node.flags_after = flags[:1] + bytes([(flags[1] & 0xFE) | int(solid)]) + flags[2:]
```

**Confidence is high for the octree inclusion rule.** The executable's DAT reader, both node-class gates, and the loose GX importer agree. An in-memory Classic DAT write and reparse changed exactly one byte in each independent test:

| Node | DAT byte offset | Change |
| --- | ---: | --- |
| `tower_a2` | `0x18FD4C` | `01` → `00` |
| `copy_of_trees` | `0x17D7F9` | `00` → `01` |
| `towers_front` | `0x18EDAF` | `01` → `00` |

The scope was read-only against the game files. The new on/off edits were verified by disassembly and in-memory serialization. Existing [in-game tests](ingame.md) establish that enabled duplicated towers, a generated cube, and the imported Tokyo Sony building can stop the ball. A live A/B test of this byte is still pending.

## Executable trace

Virtual addresses refer to the unpacked 32-bit PC executable, image base `0x400000`, SHA-256 `7f431491233264250936897540e0b15ab15e9a209d03eb9e7a9758dfea8aa51a`. The existing [DAT format notes](../format-dat.md) identify the loader and field boundaries.

| VA | Evidence |
| --- | --- |
| `0x44D4FB–0x44D522` | The DAT base reader consumes `flags_after[0]` into bit 3. At `0x44D516` it reads the next byte, masks it with `1`, shifts it left by four, and stores it at `[node+0x0C]` at `0x44D522`. |
| `0x426BA0`, `0x426A60`, `0x4268A0` | The script handlers `static_octree`, `octree`, and `flipper_octree` all call builder `0x41DF00` at `0x426C51`, `0x426B02`, and `0x42696A` respectively. `static_octree` passes the scene's node tree from scene `+0x6C` and stores the result at scene `+0x80` and `+0x88`. The other two build from a model index. |
| `0x41DF95`, `0x41E0B2`, `0x41E1AF`, `0x41E1C6` | The builder first requests bounds via vtable slot `+0x4C`. It calls slot `+0x58` to collect transformed triangles, initializes the octree from the collected vector, and subdivides it. |
| `0x4454B0` | Group slot `+0x58` (vtable `0x4989BC`) tests `[node+0x0C] & 0x10` at `0x4454BF`. A clear bit returns before child traversal. Otherwise it composes the transform and calls each child's slot `+0x58` at `0x44551E`. |
| `0x44E040` | Mesh-node slot `+0x58` (vtable `0x498D80`) checks for a mesh, then tests `[node+0x0C] & 0x10` at `0x44E087`. A set bit reaches the mesh triangle collector `0x44A0D0` at `0x44E0A3`. |
| `0x421949`, `0x414D68`, `0x414D76` | The scene step calls the collision manager at scene `+0x84`. The manager reads its `+4` slot (scene `+0x88`) and passes the built tree to the body-versus-scene collision routine `0x416A20`. The selected body collision shape can reach the octree traversal at `0x416EB9` → `0x4172E0`. That traversal recurses into intersecting cells and calls the triangle contact test `0x4179C0` at `0x417945`. |
| `0x457C47–0x457CB6`, `0x458359`, `0x4583B9` | The string `no_collide` at `0x4B547C` is read as a loose GX property with value `true;`. The caller clears the same mask `0x10` on the newly loaded group or mesh node. The DAT path reads the serialized bit directly. |
| `0x444E28`, `0x44C79C` | The ordinary model draw paths for groups and individual nodes test the separate visibility mask `0x08`. |

The collector admits polygons with either retail flag value. `0x4498D9` copies the low byte of the polygon DWORD at `+0x10` into an intermediate face record. `0x44A72A–0x44A740` copies its truth value into triangle `+0x4C` bit 0, then the triangle enters the vector at `0x44A808` either way. Both values reach the leaf contact loop `0x4174F1–0x417999`. A separate octree query at `0x419C21` checks that bit. The query flag's full meaning remains open. The material pointer travels with the triangle at `0x44A727`, and material-grouped mesh data feeds the collector. The node inclusion branches above use the node bit and mesh presence.

## Scene and script scope

- Classic, Rome, SF 2099, Yosemite, and Tokyo call `static_octree` for their scene. Ship loads `ship_rocking_v1v1` at model 401, calls `octree 401`, and uses it for the `CShipRocking` object. The separate `ship_sky_v1v1` root sits outside that model tree even though its `sky` mesh has the bit set.
- A scripted moving object can use an explicitly selected model for collision. Tokyo model 602 is loaded as `tokyo_bus_collision`, built with `octree 602`, and referenced by several `object` records. The pin model indices in Classic are 101 for the visual node, 102 for the seven-sphere proxy, and 108 for the geometry proxy. The common script sets the corresponding shape types. These links come from model indices in the scripts. A piece of scenery with a similar name gets no special treatment in the octree collector.
- `collision_flags` at `0x426490` sets the shape enum on a selected model node. It writes `RADIUS = 1` at `0x426582`, `BBOX = 2` at `0x4265B8`, and `GEOMETRY = 3` at `0x4265EE` to runtime node `+0x0E`. This is `Node.number` on disk, read at `0x44D368–0x44D372`. All 2,940 retail nodes serialize zero. The shape dispatcher at `0x4155B9` reads that field, and the separate body-versus-scene shape traversal skips a type-zero leaf at `0x416B57`. A separately selected radius, bounding box, or geometry proxy retains its own collision configuration when the visual node is edited.
- `object_is_not_solid` at `0x428350` looks up a named **game object** in a scene and clears its runtime byte at `+4` (`0x4283D2`). The retail use is SF 2099's `Fire_Water_1`.
- `physics` at `0x426F50` looks up a named game object and writes its mass and response parameters, including inverse mass at `0x427060`. `roll_material` at `0x427A70` looks up a game object and a material and appends a nine-DWORD roll-parameter entry at `0x427BC0–0x427BDB`. Static props need neither record to contribute their mesh. See the [script command reference](../format-scene.md).

## Retail pack survey

Read `common.dat` and all six original level packs from the disc Data directory with `hbtools.dat.read_dat`, passing the parsed common resource table to each level load. Node counts use `Pack.walk()`. Counts exclude the three null load records (all in level 4, tag `0x00`). There were no null child slots. Polygon counts count each referenced mesh once per pack, regardless of instancing. Flag tuples are written as hex in file byte order. `mesh_flags = 0x00` is the parser's default for groups and base nodes, which have no corresponding subtype byte.

| Field | Value | Common | 1 Classic | 2 Rome | 3 Ship | 4 SF | 5 Forest | 6 Tokyo | Total |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `tag` | `0x01` | 6 | 13 | 42 | 33 | 56 | 11 | 16 | 177 |
| | `0x03` | 265 | 79 | 112 | 107 | 195 | 117 | 562 | 1,437 |
| | `0x05` | 179 | 89 | 108 | 110 | 175 | 173 | 492 | 1,326 |
| `mesh_flags` | `0x00` | 185 | 102 | 150 | 143 | 231 | 184 | 508 | 1,503 |
| | `0x80` | 230 | 53 | 75 | 71 | 141 | 106 | 441 | 1,117 |
| | `0xC0` | 35 | 26 | 37 | 36 | 54 | 11 | 121 | 320 |
| `flags_before` | `000000` | 282 | 125 | 135 | 98 | 162 | 125 | 702 | 1,629 |
| | `000001` | 12 | 3 | 27 | 33 | 19 | 35 | 110 | 239 |
| | `000100` | 4 | 0 | 0 | 0 | 0 | 64 | 0 | 68 |
| | `000101` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| | `010000` | 122 | 37 | 44 | 55 | 89 | 18 | 87 | 452 |
| | `010001` | 6 | 13 | 32 | 40 | 93 | 13 | 100 | 297 |
| | `010100` | 23 | 3 | 2 | 22 | 58 | 45 | 41 | 194 |
| | `010101` | 0 | 0 | 22 | 2 | 5 | 1 | 30 | 60 |
| `flags_after` | `0000000000` | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 3 |
| | `0001000000` | 53 | 0 | 0 | 0 | 0 | 0 | 0 | 53 |
| | `0100000001` | 0 | 6 | 24 | 11 | 71 | 14 | 17 | 143 |
| | `0100010001` | 0 | 0 | 0 | 0 | 0 | 4 | 0 | 4 |
| | `0101000001` | 362 | 173 | 238 | 238 | 347 | 277 | 1,050 | 2,685 |
| | `0101000101` | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 5 |
| | `0101010001` | 24 | 2 | 0 | 1 | 8 | 6 | 3 | 44 |
| | `0101010101` | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 3 |
| `Polygon.flags` | `0` | 23,370 | 2,200 | 4,565 | 6,204 | 10,984 | 2,115 | 14,116 | 63,554 |
| | `1` | 0 | 224 | 712 | 433 | 492 | 5,074 | 1,526 | 8,461 |

| Pack | Nodes | Meshes | Own collision bit clear |
| --- | ---: | ---: | ---: |
| Common | 450 | 265 | 3 |
| Level 1 | 181 | 79 | 6 |
| Level 2 | 262 | 112 | 24 |
| Level 3 | 250 | 107 | 11 |
| Level 4 | 426 | 195 | 71 |
| Level 5 | 301 | 117 | 18 |
| Level 6 | 1,070 | 562 | 17 |
| Total | 2,940 | 1,437 | 150 |

The 150 nodes with the bit cleared comprise 101 mesh nodes and 49 groups. A traversal of the packed primary root using the group and mesh tests predicts additional exclusions through ancestors. In Tokyo's `tokyo` root, 311 meshes pass, five have their own bit cleared, and 107 have it set but sit below a disabled group. In Classic's `regalley_castle_v1v1` root, 56 pass and six have their bit cleared. These counts describe inclusion from those roots before additional script placement or geometry changes.

| Pack and node | Tag | Before | After | Mesh flags | Polygon flags | Observation |
| --- | --- | --- | --- | --- | --- | --- |
| Classic `laine_one` | `03` | `000000` | `0101000001` | `80` | 16 × 0, 210 × 1 | Lane, with 36 wood and 44 gutter-material faces all flagged 1 |
| Classic `region_of_laine_one__3faces` | `03` | `000000` | `0100000001` | `80` | 12 × 1 | Excluded even though every face has flag 1 |
| Classic `wall_1`, `tower_a2` | `03` | `000000` | `0101000001` | `80` | 4 × 0, 33 × 0 respectively | Eligible wall and front tower |
| Classic `regalley_galaxy` | `05` | `000000` | `0101000001` | — | — | Eligible sky group with one enabled mesh descendant |
| Classic `sky_1` | `03` | `000000` | `0101000001` | `80` | 26 × 0 | Eligible sky mesh with the same flags as the wall |
| Classic `trees`, `copy_of_trees` | `03` | `010000` | `0101000001`, `0100000001` | `C0` | 2 × 0 each | Sprite geometry with the same pair of materials, enabled and disabled respectively |
| Rome `c_tree` | `03` | `010000` | `0100000001` | `C0` | 1 × 0 | Excluded sprite tree |
| SF `gutter_l`, `step_collision` | `03` | `000000` | `0101000001` | `80` | 7 × 0, 55 × 0 respectively | Eligible gutter and collision mesh |
| SF `treeline` | `05` | `010000` | `0100000001` | — | — | Disables its subtree, including enabled mesh `cube4` |
| Tokyo `build_sony`, `skyline_b_build_a` | `03` | `000000` | `0101000001` | `80` | 149 × 0, 6 × 0 respectively | Eligible street building and distant scenery |
| Tokyo `tokyo_bus_collision` | `03` | `000000` | `0101000001` | `80` | 88 × 0 | Enabled in model 602's octree |
| Common `real_pin_collision` | `03` | `000000` | `0101000001` | `80` | 88 × 0 | Geometry proxy selected by the script |
| Common `real_pin_sphere_collision` | `05` | `000000` | `0101000001` | — | — | Seven child nodes set to the radius shape by script |

Sprite trees can be authored either way. Sky and skyline meshes can pass the bit test without being reachable by a rolling ball. The tower duplication and Sony prefab kept enabled node flags, and generated primitives inherit those flags from a retail mesh node through [the geometry builder](../../tools/hbtools/build.py).

## Rotated nodes

At `0x44A6F9` the octree builder copies the mesh-local face normal to triangle offset `+0x28`. It stores a transformed normal separately at `+0x38`/`+0x44`. The leaf loop at `0x4178FF` reads the mesh-local normal, applies only the body frame via `0x4164E0`, and passes it to the contact test at `0x4179C0`. A matrix-tilted ramp can therefore present a horizontal contact plane even when its vertices form a slope, letting a fast ball sink into it.

On export the editor bakes rotation and scale into private meshes for edited and added static subtrees. Their world-space vertices stay in place and their mesh-local normals match the slope. Subtrees containing animation or lights retain their transforms.
