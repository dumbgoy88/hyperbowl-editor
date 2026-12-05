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
| `0x421949`, `0x414D68`, `0x414D76` | The scene step calls the collision manager at scene `+0x84`. The manager reads its `+4` slot (scene `+0x88`) and passes the built tree to the body-versus-scene collision routine `0x416A20`. The shape dispatcher selects distinct octree traversals for radius, bounding-box, and geometry bodies. |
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

## Rotated nodes (contact normals)

**High confidence from disassembly.** A rotated mesh can give the `GEOMETRY` and `BBOX` body paths a mesh-local normal paired with transformed vertices. The retail ball models use `RADIUS`, whose narrow-phase test and response use the transformed normal and plane. [In-game test 14](ingame.md#test-14-2026-12-05-pass-rotated-ramps-collide-once-rotation-is-baked-into-the-mesh) reports that the fast ball climbed the 45° ramp after baking. The trace refutes the attribution of that ball symptom to `0x4179C0`. The cause of the observed difference remains open. This investigation used the executable and DATs offline.

### Triangle construction and contact

- The builder temporarily sets its input root to the identity pose for collection at `0x41E018–0x41E0B2` and restores the pose afterward. Group and mesh collectors (`0x4454CF–0x44551E`, `0x44E058–0x44E0A3`) compose descendant poses into the octree frame. `0x44A0D0` writes the transformed vertices at triangle `+0x00`, `+0x0C`, and `+0x18`. At `0x44A6F9–0x44A720` it copies the indexed face normal from `mesh+0x3C` to triangle `+0x28` verbatim. It separately computes `N = normalize(A n)` using the composed linear block `A` at `0x44A123–0x44A1BB` and `0x44A782–0x44A7C1`, then stores `N` at `+0x38` and `dot(N, v0)` at `+0x44` (`0x44A7CC–0x44A7F0`).
- The branch at `0x416E2C–0x416E3E` selects the body test from the scripted shape enum. `GEOMETRY` (3) calls `0x4172E0` at `0x416EB9`. The leaf calls `0x417280` three times at `0x4178A0`, `0x4178C4`, and `0x4178E8` to bring the octree-space vertices into the body's frame. At `0x4178FF–0x41790C`, it applies the linear part of that same frame change to the `+0x28` normal. The terrain node's rotation is absent from this normal. `BBOX` (2) similarly reads `+0x28` at `0x418D8B` before the test at `0x418DD1` and uses that normal for its response at `0x4170D7–0x4170DE`.
- `0x4179C0` loops over the geometry body's mesh points. For a point `p`, it clamps `p.y` to the supplied Y limits and subtracts the clamped value from `p.y` to get the other endpoint `q` (`0x417A39–0x417AB4`). With the supplied normal `n` and first triangle vertex `v0`, it computes `t = dot(n, v0 - q) / dot(n, p - q)`. It skips parallel segments and accepts `0 < t <= 1`, then checks `q + t*(p - q)` inside the triangle in the projection that drops the dominant normal axis (`0x417ADB–0x417EC9`). The plane comes from `v0` and `n`. The test uses the segment interval as its crossing gate and has no separate front-face or velocity-sign check. It returns the point `p` with greatest `abs(dot(n, p - v0))` among accepted samples (`0x417ECB–0x417F18`). The leaf keeps the deepest contact (`0x417951–0x417987`) and the geometry caller converts triangle `+0x28` into the response normal (`0x416FB4–0x417007`).
- The common script sets model 100 and models 103–107 (player balls) to `RADIUS` (1). This branch calls `0x417F60` at `0x4170FC`. Its leaf passes `+0x38` and `+0x44` directly into `0x4181A0` at `0x4180E1–0x4180FA`. The test requires `0 <= dot(N, center) - d <= radius`, then projects the center onto that plane, checks the triangle interior, and tests edges when needed (`0x4181B7–0x418770`). It reports overlap at the supplied center. The leaf returns the deepest `radius - distance(center, contact)` and copies `+0x38` into the contact normal (`0x41813B–0x418178`). `0x417209–0x417263` returns the normal in world space. The ball callback (`0x4137B0`) uses the shared response at `0x41BE60`, where push-out is depth times the returned normal (`0x41BEBC–0x41BEDB`). The relative contact velocity is checked later, and the impulse path requires `dot(relative_velocity, normal) < 0` (`0x41C089–0x41C114`).

### Bounds, position encoding, and scale

- Mesh `+0x70` and `+0x7C` hold local AABB endpoints. The bounds path reads them through `0x44DF70` and transforms all eight corners before taking the componentwise extrema (`0x44CA60–0x44CCCD`). Group bounds combine child boxes at `0x445140`. The octree builder queries those bounds at `0x41DF95` before resetting the input root pose for collection. The octree overlap and subdivision code works on the collected vertex positions (`0x41E969–0x41E9C7`, `0x41EBD1–0x41EC2D`). Baking can change the broad-phase boxes because it stores a new local AABB around the transformed vertices. A transformed local AABB can be looser than that rebuilt box.
- Mesh `+0x88` is the local radius and is returned directly at `0x44E020`. The body-versus-scene dispatcher obtains the **body's** radius through vtable slot `+0x48` at `0x416C2E`. The scene triangle collector has no per-terrain-mesh radius test. Changes to the positions of a mesh used as a radius proxy require a matching radius update.
- The collector checks byte `mesh+0x25` at `0x44A2A7`. If set, `0x447380` decodes each local unsigned 16-bit position component as `min + q * (max - min) / 65535` using the local bounds. The collector applies the same affine point transform afterward (`0x44A320–0x44A52A`). The float branch applies it directly (`0x44A541–0x44A6F6`). The two branches converge before copying the local normal. The retail DAT files serialize float positions (`0x44B8AD–0x44B8D6`).
- Non-uniform scale is unsafe as a serialized node transform. The DAT loader extracts translation and converts the first matrix's 3×3 block to a quaternion (`0x44D25C–0x44D330`, `0x437550`). The collector reconstructs a matrix from that quaternion and translation at `0x404180`. This round trip cannot preserve a general affine scale or shear. If a true non-uniform linear transform `A` reaches the collector, `normalize(A n)` can also tilt `+0x38` away from the geometric plane. The correct normal for such a transform uses `A^-T`. Positive uniform scale preserves the normal direction if applied consistently. Commit `787ccc6` bakes the linear transform into private meshes for edited and added static subtrees, using inverse-transpose normals and recomputing planes, bounds, and radius. Subtrees containing animation or lights retain their transforms.

### Rotation survey of the retail DATs

Read `research/original/common.dat` and `level1.dat` through `level6.dat` using `hbtools.dat.read_dat`, with the shared common pack passed to each level. Counted occurrences of nodes with a mesh, composed the first serialized matrix at each node as `parent @ local`, and extracted the closest proper rotation by SVD. Counted rotation when any entry differed from identity by more than `1e-4`. The enabled-chain count requires bit 0 of `flags_after[1]` on the mesh and each packed ancestor. These counts describe the serialized hierarchy. Scene attachment, animation, and runtime reachability were outside the survey.

| Pack | Rotated mesh nodes | Own bit set | Enabled chain | Rotated / enabled meshes under primary root |
| --- | ---: | ---: | ---: | ---: |
| Common | 52 | 50 | 48 | — |
| Classic | 14 | 14 | 14 | 1 / 56 |
| Rome | 0 | 0 | 0 | 0 / 83 |
| Ship | 1 | 1 | 1 | 0 / 81 |
| SF 2099 | 43 | 43 | 43 | 0 / 73 |
| Forest | 66 | 66 | 33 | 0 / 38 |
| Tokyo | 117 | 117 | 45 | 0 / 311 |
| Total | 293 | 291 | 184 | 1 / 642 |

The primary roots are `regalley_castle_v1v1`, `roman_v1v1`, `ship_rocking_v1v1` (model 401's octree), `s_f_2099_v1v1`, `forest`, and `tokyo`. The one enabled rotated exception is Classic's two-polygon `sky_group/regalley_galaxy/gal` at about 94.84°. Tokyo's primary root contains 72 rotated meshes with their own bit set, all pruned by disabled ancestors. Enabled rotated instances elsewhere include Classic's `reg_tops` disks, SF 2099's tram and sky-ship meshes, and Tokyo's `tokyo_train_bridge` cubes. The named packed model roots used by the Rome, SF 2099, and Tokyo `octree` and `flipper_octree` commands also had zero enabled rotated meshes (22 eligible mesh nodes across those roots). **High confidence for the packed counts.** The primary-root pattern is consistent with pre-oriented lane geometry. The flag survey cannot establish a universal retail authoring rule.
