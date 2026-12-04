# HyperBowl Arcade Edition DAT packs

This describes the original 32-bit PC release. The addresses are virtual addresses in the unpacked x86 executable with image base `0x00400000` and SHA-256 `7f431491233264250936897540e0b15ab15e9a209d03eb9e7a9758dfea8aa51a`.

## Conventions and file layout

All multibyte values are little-endian. The stream is byte-packed. There is no alignment between fields, signature, version field, index of names, or file-level compression. The scene script directs reads from a memory-mapped cursor at `0x0056B0F4`. Numeric offsets in record tables are relative to the start of the named block. Rows marked **C** have their encoding and stated meaning confirmed from code. **I** is inferred from retail data. **?** means the width and placement are confirmed from code and the meaning is open.

| Order | Contents | Confidence |
| --- | --- | --- |
| Common only | Sound blobs in active `sound` command order. There are 163 in the retail pack. | **C** order and blob layout, **I** count for this edition |
| All packs | One object record per `load` on the mapped path, in script order. Each starts with a `u32` marker. | **C** |
| All packs | Zero fill to the physical file size. The engine stops reading when the script stops issuing pack reads. | **C** stopping rule, **I** zero-only padding in retail files |

An object marker of `2` is followed by a tagged node. Marker `0` occupies four bytes and carries no node. A tagged node with tag `0` also produces a null node, occupying one byte after the marker. The three `traffic_1`, `traffic_2` and `traffic_3` loads in level 4 each use `02 00 00 00 00`. Most files start with marker `2`. In `common.dat`, the first four bytes are the first sound's 26-byte metadata length. The first object starts at `0x17745E2`.

A string is a `u32` byte count, followed for a positive count by that many bytes and one NUL. Count zero carries no NUL. Shipped names use ASCII. The codec maps other bytes individually through Latin-1 to preserve them.

### Shared object table

The executable initializes its table with a null slot at index 0. For a resource reference, read a `u32` ID. An existing ID reuses its table entry and consumes no body. For a first definition, allocate and append the resource to the table before reading its inline body. The writer assigns consecutive IDs in that same traversal order. Mesh, material, texture, linked texture slot, and animation records all use this table. A reference alone has no type tag. Its type comes from the field containing it. An optional reference has a preceding presence field, generally `u32` with values 0 and 1. The per-polygon material presence uses `u8`.

Retail `common.dat` defines IDs 1–828. Each separately loaded level extends that table starting at 829. All six levels use the common default material at ID 198. RegAlley also refers to common materials 202, 740, and 745. Consequently a level needs its matching `common.dat` even for a lossless parse. **C** for the table mechanism, **I** for the counts and sample IDs.

## Tagged nodes

Read one `u8` class mask and take the first matching row in the following table.

| Mask | Class and prefix before base node body | Confidence |
| --- | --- | --- |
| `0x04` | `C3DGroup`. Read `u16` child count. Read the base body, then recursively read that many tagged nodes. | **C** |
| `0x10` | `C3DLight`. Read a 66-byte class prefix, then the base body. Prefix at +0 `u8`, +1 `f32`, +5 and +21 two `f32[4]` vectors, +37 four `f32` scalars, +53 `f32[3]`, +65 `u8`. | **C** layout, **?** individual field names |
| `0x02` | `C3DObject`. Read `u8` object flags. Bit 7 introduces a mesh reference. Bit 6 copies into runtime object field `+0x5C`. Then read the base body. | **C** layout, **?** bit 6 meaning |
| `0x01` | `C3DNode`. Base body directly follows. | **C** |
| `0x00` | Null node. Consumes no body. | **C** |

The shipped streams use non-null tags `0x01`, `0x03`, and `0x05`. The light subtype is present in the executable. The shipped scene's standalone `load_light` takes its separate GX file path.

Base body starts with the node name. The following offsets are relative to the byte immediately after that string.

| Offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0 | `u8[3]` | Three booleans for bits 0–2 of the engine's node flags. | **C** bit mapping, **?** exact flag names |
| 3 | `f32[4][4]` | Local transform. Rows are stored consecutively. Translation occupies elements 3, 7, 11. The loader separates rotation and translation. | **C** |
| 67, 131, 195 | `f32[4][4]` each | Three more matrices. The retail read path advances over them. | **C** layout and skip behavior, **?** intended roles |
| 259 | `u32` | Copied into a 16-bit node member at runtime offset `0x0E`. | **C** read and truncation, **?** semantics |
| 263 | optional ref | Default/attached animation track, installed at runtime offset `0x4C`. | **C** |
| next | playback block | Always serialized, even on unanimated nodes. See below. | **C** |
| next | `u8[5]` | Individual booleans mapped to node flag bits 3–7. Playback can change bits 3 and 7 together from the frame visibility bitset. | **C** bit mapping, **?** remaining flag meanings |
| next | tagged node array | The group's children. Parent pointers are installed when loading. | **C** |

In level 1, `0x4` is group tag `0x05`, `0x5` is child count 16, `0x7` is name length 20, and `0x154` is the first child tag. `real_ball` has a non-identity local translation of about (0.008, 0.419, 39.278).

## Mesh body

| Offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0 | `u32` | Stored reference-count field. The object's loader sets its newly loaded mesh count to one. | **C** |
| 4 | string | Mesh/body name. | **C** |
| next +0/+4/+8 | `u32` each | Position count, UV count, normal count. | **C** |
| next | `f32[position_count][3]` | Local XYZ. | **C** |
| next | blob | UVs, `u16[uv_count][2]`. | **C** |
| next | blob | Vertex normals, `u16[normal_count][3]`. | **C** |
| next +0/+4 | `u32` each | Polygon count and byte size of the contiguous polygon block. | **C** |
| next | polygon block | Variable-sized faces, detailed below. | **C** |
| next | material references | One optional material per polygon, in the same order. Presence width is `u8`. | **C** |
| next +0/+12 | `f32[3]` each | Local AABB minimum and maximum. | **I** meaning, **C** layout |
| next +24 | `f32` | Radius about the local origin. Matches the maximum position length in retail meshes. | **I** meaning, **C** layout |

A generic blob starts with `u32 header_bytes` and `u32 payload_bytes`, followed by both spans. For quantized UVs and normals the header is `f32 minimum, f32 maximum`. The payload is unsigned little-endian 16-bit data. Decode each component as `minimum + q * (maximum - minimum) / 65535`. The range is shared by the whole vector array. There is separate indexing for the positions, UVs, and vertex normals.

| Polygon offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0 | `u32` | Corner count. | **C** |
| 4 | `f32[3]` | Face normal. | **I** meaning, **C** layout |
| 16 | `u32` | Face flags. Observed 0 and 1. | **?** |
| 20 | `f32` | Plane constant `dot(normal, point)`. | **I** meaning, **C** layout |
| 24 | `u32` | Serialized runtime material pointer slot. Preserve its original value. The loader replaces it from the material reference. | **C** |
| 28 | corner array | `corner_count` entries at 12 bytes each. | **C** |

| Corner offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0 | `u16` | Position index, zero-based. | **C** |
| 2 | `u16` | UV index, or `0xFFFF` when absent. | **I** |
| 4 | `u16` | Vertex normal index, or `0xFFFF` when absent. | **I** |
| 6 | `u16` | Preserved field. Zero on shipped corners. | **?** |
| 8 | `u32` | Packed `0xAARRGGBB` vertex color. | **I** |

The on-disk mesh uses polygon loops. In RegAlley, the loop winding as measured against the serialized face normal is clockwise for all nondegenerate faces. The GLB exporter orients the triangles to that normal and triangulates the loops. It uses authored per-corner normals and UVs where supplied.

## Materials and textures

Material reads start at `0x45E200`. The GX material parser at `0x456B82` through `0x4570EA` confirms the color and shininess assignments to the same runtime fields.

| Offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0, 4 | `u32` | Runtime words at `+0x0C` (reference count) and `+0x10` (usage open). | **C** first, **?** second |
| 8 | optional ref | Primary texture. | **C** |
| next | optional ref ×2 | Auxiliary linked texture slots. | **C** layout, **?** shader-layer semantics |
| next +0/+4/+8 | `f32, f32, f32[3]` | Legacy properties at runtime `+0x20, +0x24, +0x28`. | **?** |
| next block +20/+24/+28/+29/+33 | `f32, f32, u8, f32, f32` | Legacy properties at runtime `+0x34, +0x38, +0x3C, +0x40, +0x44`. Offsets are relative to the start of the preceding property block. | **?** |
| next | string | Material name. | **C** |
| next +0/+16/+32 | `f32[4]` each | Diffuse RGBA, emission RGBA, specular RGBA. | **C** |
| next +48 | `f32` | Shininess. | **C** |
| next +52/+53/+57/+61/+65 | `u8, f32, f32, f32, u8` | Runtime fields `+0x90, +0x94, +0x98, +0x9C, +0xA0`. Offsets are relative to diffuse color. | **?** |

A linked texture slot consists of an optional texture reference followed by an optional reference to the next slot. A texture itself can link to another texture, including chains used by animated surface materials. The exporter represents the primary texture or an available head slot as a single PNG image using the base mip. Its diffuse, emissive, roughness and transparency mappings are preview approximations of the engine's material behavior.

| Texture offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0 | `u8` | Selects alpha-capable target pixel format. | **C** |
| 1 | `u8` | Participates in the hardware-dependent mip selection path. | **C** observed use, **?** full semantics |
| 2, 6, 10 | `u32` | Fields copied to runtime +0x2C, +0x30, +0x34. | **?** |
| 14, 18 | `u32` | Width and height. The texture creation path checks the 256-pixel limit on each axis. | **C** |
| 22 | `f32` | Value at runtime `+0x44`. | **?** |
| 26 | `u32` | Image-payload presence flag. | **C** |
| 30, 34 | `u32, i32` | If present, source alpha indicator and requested mip count. `-1` means `floor(log2(min(width,height))) + 1`. | **C** |
| 38 | blob | If present, serialized image mip data. | **C** |
| next | optional ref | Next linked texture record. | **C** |

Texture blob metadata is `u32 decoded_length, u32 stored_length, u8 codec`. Codec 0 stores raw bytes and codec 3 uses LZSS. Each consumed mip consists of tightly packed **RGBA8888** in row order. Width and height shift right at each level, and the level arrays are concatenated from largest to smallest. The packed writer reserves `floor(width * height * 16 / 3) + 1` decoded bytes even for shortened or rectangular mip chains. Bytes after the requested mips are unused. On-disk textures use no palette. `0x4408E0` converts the RGBA data for the graphics device, including RGB565 or ARGB4444.

## Motion and collision

| Animation track offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0 | `u32` | Stored reference count. | **C** |
| 4, 16 | `f32[3]` | Minimum and maximum translations. | **C** |
| 28 | `u32` | Number of stored key records `N`. | **C** |
| 32 | `i16[N][7]` | Key quaternions and translations. | **C** |
| `32 + 14*N` | `u8[ceil(N/8)]` | Per-frame visibility bitset. Frame 0 is the low bit of byte 0. | **C** |
| next +0/+4/+8 | `u32, f32, u8` | Playback frame count, duration, and flag bits. Bit 6 enables visibility updates. In looping playback, bit 7 restarts the track on reaching the last frame. With bit 7 clear, playback can sample the last frame before restarting. | **C** |

Each key consists of quaternion `w,x,y,z` followed by `tx,ty,tz`. Quaternion components convert with `q / 32767`. For a translation component use `min + (max - min) * q / 32767`. Stored keys and playback frame count can differ. The loader supports independent playback state and a secondary track reference.

| Playback offset | Type | Meaning | Confidence |
| --- | --- | --- | --- |
| 0 | `f32` | Seconds per frame (or equivalent runtime time units). | **C** formula from `0x450670` |
| 4, 5 | `u8, u8` | Loop flag and a second flag with unresolved purpose. | **C**, **?** second flag |
| 6 | `f32` | Elapsed playback interval. | **C** |
| 10 | `u8` | Activity flag, checked with presence of the track. | **C** |
| 11 | `f32` | Positive duration override. Otherwise the track duration is used. | **C** |
| 15, 19 | `i32, i32` | First and last frames. Loaded into signed 16-bit runtime fields. | **C** |
| 23 | `f32` | End-state/hold timer. | **I** meaning, **C** layout |
| 27 | `u8` | Suppresses incrementing elapsed time. | **C** |
| 28 | `f32` | Additional runtime timer at `+0x1C`. | **?** |
| 32 | optional ref | Playback animation track. | **C** |

The level geometry includes collision-source models. The script's `static_octree` and `flipper_octree` paths construct octrees from loaded nodes at runtime through `0x426BA0` and `0x4268A0`. The pack's object and audio reads account for all nonzero data in the seven retail files. The known readers contain no serialized octree block. The `anim_load` and `load_light` handlers can read loose GX animation and light assets. For example, RegAlley ships `RegAlley_start.gaf` and `RegAlley_Bowling.lgt`. The exporter uses the serialized static transforms. Playback and game-script placement are outside the GLB preview.

## Sound blobs and LZSS

A common sound entry uses the generic blob wrapper. The 26-byte header consists of `u32 decoded PCM bytes`, `u32 stored payload bytes`, and an 18-byte Windows WAVEFORMATEX structure. WAVEFORMATEX contains format tag and channels as `u16`, sample rate and average bytes/sec as `u32`, then block alignment, bits per sample, and extension length as `u16`. This edition uses PCM format tag 1 and extension length 0. The sound ID and file name come from the scene script. The audio payload's leading byte selects the codec.

| Codec | Shipped PCM | Encoding | Confidence |
| --- | --- | --- | --- |
| 0 | 16-bit | Raw PCM after the codec byte. | **C** |
| 1 | 16-bit | One μ-law byte per sample. | **C** |
| 2 | 16-bit | LZSS compressed μ-law data. | **C** |
| 3 | 8-bit | LZSS compressed raw 8-bit PCM. | **C** |

The LZSS decoder uses a 4096-byte circular window. The executable initializes the first 4078 bytes to spaces and sets the initial write cursor to `0xFEE`. A flag byte controls up to eight tokens in least-significant-bit order. A set bit copies one literal. A clear bit reads two bytes `a,b`, gives match offset `a | ((b & 0xF0) << 4)` and length `(b & 0x0F) + 3`. The decoder appends copied bytes into the same window, allowing overlapping matches. For 16-bit sound, the game inverts each μ-law byte, extracts the sign bit and class bits 4–6, then adds the class bias to the low-nibble mantissa shifted by `class + 3`. Biases are `0,132,396,924,1980,4092,8316,16764`. **C** from `0x43AD30`, `0x43B310`, and the sound decoder at `0x43B4E0`.

## Executable entry points

| VA | Role |
| --- | --- |
| `0x0040CAA8` | Pushes `common.dat` at `0x004B2904`. Calls pack setup at `0x0040CB1C`. |
| `0x0040CC20` | Stage switch. Filename operands at `0x0040CC76`, `0x0040CD54`, `0x0040CE3B`, `0x0040CF1C`, `0x0040D003`, `0x0040D0E7`. |
| `0x00453680`, `0x004539A0`, `0x004539F0` | CreateFileA, CreateFileMappingA and MapViewOfFile in setup. Unmap/close in teardown. Cursor progress update. |
| `0x0040C420`, `0x00427630` | Scene execution and `load` handling. Marker read at `0x0042786F`. |
| `0x00458C80`, `0x00458B00` | Root class dispatch and recursive group loading. |
| `0x00445940`, `0x0044D0B0`, `0x0044E2D0`, `0x00446100` | Group prefix, common node body, mesh-node subtype, light-node subtype. |
| `0x0044B6A0`, `0x0044D620`, `0x0043B240` | Mesh body, per-polygon material resolution, quantized vector decode. |
| `0x0045E200`, `0x0045E9A0`, `0x0045F010` | Material, texture, and auxiliary texture slot. |
| `0x0043B080`, `0x0043AD30`, `0x004408E0` | Generic blob read, LZSS, texture upload and conversion. |
| `0x0044FB20`, `0x004506F0`, `0x0044F280`, `0x00437780` | Track read, playback-state read, frame sampling, quaternion expansion. |
| `0x0042C950`, `0x0043B4E0` | Sound registration from the script, sound decode. |
| `0x00427C70`, `0x00427410` | `anim_load` and `load_light` script handlers. |

The executable also contains writers. Root and group writing use `0x00459096` and `0x00458A30`. Other writer entries are node `0x0044CD20`, mesh `0x0044B250`, blob `0x0043B020`, material `0x0045E6B0`, texture `0x0045EE70`, and playback state `0x00450A70`.

## Retail comparisons

Resource counts are definitions introduced in that file. They exclude references inherited by a level from the common table.

| File | First root | Used bytes | Zero padding | Non-null roots | Nodes | Meshes | Materials | Textures | Motion tracks |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| common.dat | scoreboard_jet | 30,124,066 | 375,934 | 39 | 450 | 265 | 94 | 113 | 318 |
| level1.dat | regalley_castle_v1v1 | 2,045,292 | 454,708 | 3 | 181 | 79 | 24 | 16 | 27 |
| level2.dat | roman_v1v1 | 3,467,962 | 1,532,038 | 6 | 262 | 112 | 40 | 47 | 0 |
| level3.dat | ship_sky_v1v1 | 2,521,817 | 7,478,183 | 4 | 250 | 107 | 40 | 30 | 2 |
| level4.dat | s_f_2099_v1v1 | 3,672,221 | 6,327,779 | 19 | 426 | 195 | 165 | 131 | 77 |
| level5.dat | forest | 3,188,332 | 311,668 | 10 | 301 | 117 | 19 | 20 | 171 |
| level6.dat | tokyo | 6,001,558 | 5,998,442 | 46 | 1,070 | 562 | 155 | 262 | 51 |

All six levels share the same stream and resource formats despite the differences in audio, animation and mesh use. Level 2 has no inline motion tracks. Level 5 defines more tracks than meshes. All 619 texture blobs decode, including five that fall back to raw encoding. The seven round trips are byte-identical.

## Tooling

```sh
PYTHONPATH=tools .venv/bin/python -m hbtools.dat info research/original/level1.dat
PYTHONPATH=tools .venv/bin/python -m hbtools.dat list research/original/level1.dat --all
PYTHONPATH=tools .venv/bin/python -m hbtools.dat export research/original/level1.dat -o research/export/level1.glb
PYTHONPATH=tools .venv/bin/python -m hbtools.dat export research/original/level1.dat --object laine_one -o research/export/lane.glb
PYTHONPATH=tools .venv/bin/python -m unittest discover -s tests -p test_dat_roundtrip.py -v
.venv/bin/python tools/re/pe_inspect.py --string level1.dat
.venv/bin/python tools/re/pe_inspect.py --disasm 0x458b00 --size 0x175
```

Use a sibling `common.dat` or provide `--common /path/to/common.dat`. The tests look in `HB_DATA` if set, then `research/original` and the local disc installation. The library uses Python and NumPy. Its writer assigns resource IDs from the emitted graph, writes field values and raw encoded payloads, and pads to the original physical size when the graph fits. When making edits, keep script load order and resource sharing consistent. Regenerate mesh bounds and affected normals or plane values after changing geometry. Rewriting the common graph can change the indices expected by existing level packs. The test verifies editing and reparsing in Python. In-game loading of an edited stream remains unverified.

The GLB follows the container, accessor, and embedded PNG rules in the [Khronos glTF 2.0 specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html).
