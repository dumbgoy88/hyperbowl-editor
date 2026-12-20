# HyperBowl patchers

Small Windows programs (9 KB, no installer), one per patch. They change `Hyperbowl_unpacked.exe`, the DRM-free
HyperBowl Arcade Edition exe, and combine: each one adds or removes only its own patch.

| Patcher | What it does |
|---|---|
| `HyperBowl-Seamless-Camera-Patcher.exe` | Seamless camera turning (below) |
| `HyperBowl-Controller-Patcher.exe` | The left stick of an Xbox-style (XInput) controller rolls the ball, like the trackball. The mouse keeps working |
| `HyperBowl-All-Patches-Patcher.exe` | Both at once (and updates older versions). Run again to remove both |

**Download:** [HyperBowl Patches 1.0](https://github.com/dumbgoy88/hyperbowl-editor/releases/tag/hyperbowl-patches-1.0)
(`HyperBowl-All-Patches-Patcher.exe`, camera + controller). The editor's *Game* menu has the same patches.

## Seamless camera turning

On stages where the camera turns with the ball (`lock_forward 0`), the camera keeps turning smoothly all the way
round instead of swinging back the long way when the ball heads backwards. Stages whose camera faces down the lane
play exactly as before.

The older [Seamless Camera Patcher 1.0](https://github.com/dumbgoy88/hyperbowl-editor/releases/tag/camera-patcher-1.0)
release has only this patch and refuses an exe that has the controller patch; use HyperBowl Patches 1.0 instead.

## Controller support

The left stick of controller 1 works like moving the trackball steadily: up rolls forward, sideways steers, and the
further you push, the faster it "moves" (full tilt = 1,500 mouse counts a second forward and back and 2,250
sideways, so steering is extra responsive; the same at any frame rate). It
follows the stage's trackball force. Small movements near the centre are ignored. Without a controller, or on
Windows without XInput, nothing changes. Run on an exe with an older version of this patch, the patcher offers to
update it.

## Using it
1. Put the patcher in the HyperBowl folder, next to `Hyperbowl_unpacked.exe`, and run
   it. You can also drag `Hyperbowl_unpacked.exe` onto it. On Linux: `wine <patcher>.exe`.
2. Click **Yes**. The original is kept as `Hyperbowl_unpacked.original.exe`.
3. To remove the patch, run it again.

It only patches the original exe (checked by SHA-256, apart from the other known patch) and leaves anything else
alone. Command line: `<patcher>.exe [path\to\Hyperbowl_unpacked.exe] [/yes] [/quiet]`.
Exit code: 0 done, 1 cancelled, 2 error.

## Building
```sh
python tools/patcher/make_header.py   # only after changing tools/hbtools/exe_patch.py (needs the original exe)
tools/patcher/build.sh                # → dist/HyperBowl-*-Patcher.exe (clang, lld-link, llvm-dlltool)
```
The program contains only the patch's own bytes and checksums, no game code. `patch_data.h` is generated;
`tests/test_exe_patch.py` checks it against `exe_patch.py` and runs the built patchers under Wine.
