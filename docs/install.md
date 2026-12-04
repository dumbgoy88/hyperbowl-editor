# Install layout (local machine)

- Game root: `~/Games/Hyperbowl/` (HyperBowl **Arcade Edition** CD-ROM, original PC release, 2001-2002)
- Disc contents: `~/Games/Hyperbowl/disc/HyperSrc/` (`Data/` holds all assets)
- Installed (Wine prefix): `~/Games/Hyperbowl/prefix/drive_c/Hyper Entertainment/HyperBowl Arcade Edition/`
- Launcher: `~/Games/Hyperbowl/play-hyperbowl.sh` (runs `Hyperbowl_unpacked.exe`, a CD-Cops-free unpacked exe, from the installed dir)
- The game loads assets from the **installed** `Data/` folder.

## What a stage is made of
| File | Role | Status |
|---|---|---|
| `v5-<name>scene<N>.enc` | Scene script (plain text, every byte XOR 0xFF). Declares scenes, loads geometry, objects, physics, sounds | Decoded |
| `level<N>.dat` / `common.dat` | Binary packs of geometry/textures referenced by scripts | Under analysis |
| `*.lgt`, `*.GMF`, `*.GRP` | Text "gx" format (lights, materials, groups) | Text |
| `*.GAF` | Animations (camera/object) | TBD |
| `*.bwl` | 2D images/UI (TIFF-like, `MM\0*` header) | TBD |
| `NN-NNNN.rec` | Recorded attract/demo animations per scene | TBD |
| `level<N>.zip` → `level<N>.db` | Encrypted 57-102 MB blobs. **Not in the MSI file table, not installed, not referenced by the exe** | Probably unused |

Scene index → stage: 1 RegAlley, 2 Roman, 3 Forest (Yosemite), 4 Ship, 5 San Francisco, 6 Tokyo.
