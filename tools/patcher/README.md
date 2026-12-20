# HyperBowl Seamless Camera Patcher

A small Windows program (9 KB, no installer) that adds the seamless camera patch to `Hyperbowl_unpacked.exe`, the
DRM-free HyperBowl Arcade Edition exe. It's the same patch as the editor's *Game → Seamless Camera Turning*.

**Download:** [Seamless Camera Patcher 1.0](https://github.com/dumbgoy88/hyperbowl-editor/releases/tag/camera-patcher-1.0).

On stages where the camera turns with the ball (`lock_forward 0`), the camera keeps turning smoothly all the way
round instead of swinging back the long way when the ball heads backwards. Stages whose camera faces down the lane
play exactly as before.

## Using it
1. Put `HyperBowl-Seamless-Camera-Patcher.exe` in the HyperBowl folder, next to `Hyperbowl_unpacked.exe`, and run
   it. You can also drag `Hyperbowl_unpacked.exe` onto it. On Linux: `wine HyperBowl-Seamless-Camera-Patcher.exe`.
2. Click **Yes**. The original is kept as `Hyperbowl_unpacked.original.exe`.
3. To remove the patch, run it again.

It only patches the exact original exe (checked by SHA-256) and leaves anything else alone.
Command line: `HyperBowl-Seamless-Camera-Patcher.exe [path\to\Hyperbowl_unpacked.exe] [/yes] [/quiet]`.
Exit code: 0 done, 1 cancelled, 2 error.

## Building
```sh
python tools/patcher/make_header.py   # only after changing tools/hbtools/exe_patch.py (needs the original exe)
tools/patcher/build.sh                # → dist/HyperBowl-Seamless-Camera-Patcher.exe (clang, lld-link, llvm-dlltool)
```
The program contains only the patch's own bytes and checksums, no game code. `patch_data.h` is generated;
`tests/test_exe_patch.py` checks it against `exe_patch.py` and runs the built patcher under Wine.
