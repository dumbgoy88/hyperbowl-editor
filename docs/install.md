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

Scene numbers (from `declare_scene`): 0 common, 1 Classic/RegAlley, 2 Rome, 3 High Seas/Ship, 4 SF 2099, 5 Yosemite/Forest, 6 Tokyo. Note the script *filenames* use different digits (`v5-forestscene3`, `v5-shipscene4`, `v5-sanfranciscoscene5`); the packs follow the scene number (`level3.dat` Ship, `level4.dat` SF, `level5.dat` Forest).

## Other disc files (checked)
- `HyperSrc/HyperBowl.exe`: a small launcher stub. `Hyperbowl.W_X` is the CD-Cops-wrapped real game exe. `HYPERBOW.QZ_` is a Delphi CD-Cops helper (references `CD32COPS.DLL`, `HYPERENT_HYPERBOWL040302.CRC`, `Hyperbowl.W_X`). `CDCOPS.DLL` is the DRM. We use Raymonf's unpacked exe, so none of this matters for modding.
- `HyperSrc/HyperBowl.chm`: the player help file. No technical/modding information. Useful game facts:
  - Lanes and difficulty: Classic (Beginner), Pins of Rome (Intermediate), Yosemite (Intermediate), High Seas, San Francisco 2099, Tokyo.
  - 30-second time limit per roll, with a clock in the upper right.
  - F8 on lane select deletes that lane's high scores. Left/Right arrows change ball sensitivity. ESC pauses.
  - Attract mode plays animated previews of each lane (the `.rec` files).
- Root: MSI installer, InstallShield `setup.exe`, DirectX 8.0a/8.1 redistributables.
