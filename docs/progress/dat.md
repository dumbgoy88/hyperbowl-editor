# DAT work log

## Done

- The reader and structural writer in `tools/hbtools/dat.py` reproduce all seven retail packs byte-for-byte. The exporter writes both whole packs and a named subtree. The Khronos validator reported zero errors and zero warnings on all seven GLBs and a standalone RegAlley root.
- `research/export/level1.glb` contains 181 nodes, 79 meshes, 4,646 triangles, and 16 RGBA PNG textures. Blender imported it and saved `research/export/level1.png`. The world AABB is approximately (-1922.26, -1922.26, -1913.14) to (1922.26, 1922.26, 1938.14), including the sky. Every image decoded.
- The executable opens the mapped pack at `0x453680`. The read cursor is `0x56B0F4`. The scene `load` handler at `0x427630` reads a marker at `0x42786F`, then dispatches the root at `0x458C80`. Group recursion is at `0x458B00`, the common node body at `0x44D0B0`, and mesh data at `0x44B6A0`. The level 1 root tag is at `0x4` and its first child tag is at `0x154`.
- `common.dat` starts with 163 audio blobs, then its first object marker at `0x17745E2`. It defines IDs 1–828 in a shared resource table. The separate level streams each inherit the common table. Level 1 ends at `0x1F356C` before zero padding.
- The `0x44FB20` resource holds a signed 16-bit WXYZ quaternion and XYZ translation in each 14-byte record. Playback at `0x44F280` interpolates them. The companion controller is read at `0x4506F0`. The stage script builds collision octrees from nodes.
- Textures are straight RGBA bytes with raw or 4 KiB-window LZSS storage and one or more mip levels. Texture reader `0x45E9A0`, material reader `0x45E200`, LZSS `0x43AD30`. The decoder successfully opened 619 texture resources and decoded all 163 audio records.

- `docs/format-dat.md` records field offsets and confidence labels, executable addresses, and a comparison of the retail packs. `tests/test_dat_roundtrip.py` checks all seven original byte streams and verifies that edits to the graph and an RGBA image survive serialization.

- Final verification passed on the original disc files and the local copies. The Level 1 PNG is a Blender render at 880×540. The GLB validator reported zero errors and warnings after the material edits.

## In progress

- DAT reverse engineering and the requested export are complete. In-game testing of modified packs belongs to the editor integration.

## Next

- The editor can load with `read_dat(path)`, use `Pack.roots` or `Pack.walk()`, and read `Node.mesh`, `Mesh.positions`, `Mesh.polygons`, and `Node.matrix`. Assigning a new name or matrix and calling `Pack.write(path)` serializes the object graph. The related common pack is loaded automatically from the same folder.

## Gotchas/dead ends

- The first DWORD of a level usually equals 2 because it is the first `load` result marker. The first DWORD of `common.dat` is 26 because it is the audio header size. Neither is a version nor an object count.
- Level 4 has three marker-2 null roots. They occupy five bytes each and matter to the script's load order.
- The renderer consumes clockwise polygon loops in the source coordinate system. Export uses the face normal to orient glTF triangles. The GLB is a static preview with a single image per material and approximate shading.
- The filenames and the scene indices differ. On disk level3 is Ship, level4 is SF, and level5 is Forest. Keep retail numbering when editing.
- Some legacy material/texture fields and node flags still have unknown meanings. Preserve their values. No modified pack has been loaded in-game yet.
