# In-game verification log

## How to test (no desktop clicking needed)
1. Back up the installed files you'll replace (`~/Games/Hyperbowl/hbeditor-backups/<timestamp>/`).
2. Copy the test files into `~/Games/Hyperbowl/prefix/drive_c/Hyper Entertainment/HyperBowl Arcade Edition/Data/`.
3. Start the game with `python tools/gametest.py launch` as a **long-lived background job**. It runs the user's
   `play-hyperbowl.sh` (gamescope + the unpacked exe). If the parent shell dies, gamescope kills the game.
4. `tools/gametest.py shot x.png` screenshots it (800x600). Use `key Return` to drive menus.
   Lane select -> Return -> Return (1 player) -> the stage is playing.
5. `tools/gametest.py kill`, then restore the backups and `cmp` them against `research/original/`.

Gotchas: ImageMagick `import` on this machine has no X support (it gives a misleading "missing an image filename"
error), so use the Xlib GetImage in gametest. A plain `wine explorer /desktop=...` launch exits. The desktop
`HyperBowl.exe` shortcut is the CD-Cops stub and exits. Only `play-hyperbowl.sh` works.

## Test 1 (2026-12-03): PASS
Classic stage: `level1.dat` re-written by `hbtools.dat` with material `a_wood_regalley_v1v1`'s texture (256², 3 mips)
replaced by a magenta checker, plus `v5-regalleyscene1.enc` with `parameter 1 bowl_time 25` -> `99`.
Result: the game loaded normally, the lane rendered as the checker, and the timer counted down from 99. Originals restored
and verified. So the `.dat` writer and the scene encoder both produce files the real game accepts.
Not yet tested: geometry/transform edits, added or removed objects, size changes to a pack.

## Test 2 (2026-12-03): PASS
`level1.dat` with node transforms edited via `Node.matrix` (local transform, `matrices[0]`, translation in column 3):
`towers_front` y += 6, and the pin rack group `a_pin_1_10` x += 1.5.
Result: the stage loaded, and the pins sat visibly off-centre under the pin-house (as edited). The harness rolled
the ball (`gametest.py roll`, XTEST relative mouse motion) and it knocked down the shifted pins and scored a SPARE.
**Conclusion: game-object start positions come from the `.dat` node transforms, and physics/scoring follow them.**
The tower raise wasn't conclusively visible (the camera differed between captures). Originals restored and verified.
Harness notes: the first `key Return` at the attract screen only wakes the menu. The sequence is Return (lane),
Return (players), Return (accept name), then the stage plays.

## Test 3 (2026-12-03): PASS (end to end through editor code)
Opened Classic from the *installed* Data dir with `NativeBackend.open_stage`, edited nodes through `Document.set_node_edits`
(`a_pin_1_10` rotated 180° about Y, `towers_front` +6 Y), exported with `NativeBackend.export` (script re-encoded
byte-identical, plus `level1.dat`), installed with `io.install.install_files` (automatic backup), played, then restored with
`io.install.restore_files`. Both files were byte-identical to the originals after the restore.
In-game: the stage loaded and played normally, and rolls knocked pins down. The rack stood in front of the pin-pit opening
instead of under the roof, consistent with the 180° turn about its front pivot. The rotation itself can't be confirmed
from the bowler camera. Capture tip: grab a burst (every 0.35 s) right after `roll`; single grabs are easy to mistime.

## Test 4 (2026-12-03): PASS. Duplicated nodes render AND collide
`level1.dat` with a deep copy of the `towers_front` group (new Node objects, *shared* Mesh/material resources,
so the writer emits back-references) appended as a 17th child of the `regalley_castle_v1v1` root, shifted
x +10.1, z −17 so one tower stands mid-lane. The pack stayed 2,500,000 bytes (it fits in the padding).
Result: the stage loaded, the extra tower stood on the lane in front of the pins, and the rolled ball stopped
against its wall. **Adding objects by duplicating nodes works, including collision**, and needs no new stream entries.
Note: mesh `stored_ref_count` is 2 on every retail mesh regardless of use count, so sharing meshes is safe.

## Test 5 (2026-12-03): PASS. Duplicate through the editor pipeline
`Document.duplicate_nodes` on `towers_front`, then the copy was moved (x −10.1, z −17) and rotated 45° Y via
`set_node_edits`, exported with `NativeBackend.export` and installed with `install_files` (with backup). In-game, the
rotated copy stood on the lane in front of the pin-house. Restored with `restore_files`, byte-identical.

## Test 6 (2026-12-03): PASS. `trackball_force` really is mouse-to-ball force
Via the Stage Settings model (`set_setting(stage, "trackball_force", 7000)`, Classic default 700), exported and installed
by the editor (script only). With the same harness roll (`roll 50 -30`), the ball reached the pins about 1.2 s after the
input and knocked down 7. At 700 it took about 4.5 s (test 3). The setting is marked verified in `model/settings.py`.
Restored with `restore_files`, byte-identical.

## Test 7 (2026-12-03): PASS. A brand-new mesh renders, is textured, and collides (the plan's M3 gate)
`hbtools.build.build_mesh` built a 2×2×2 box from scratch (6 quads, generated UVs, faces reversed to the engine's
clockwise winding, Newell normals plus plane constants, flags 0) using Classic's existing stone material
`a_clay_tone_v1v1`. `object_node` (cloned from a retail mesh node) attached it to the level root at lane centre.
In-game: the textured stone cube stood on the lane hiding the centre pins, the rolled ball stopped against it,
and the roll ended "OUT OF TIME" with 0 pins. Restored and verified.

## Test 8 (2026-12-03): PARTIAL PASS. An editor-made ramp loads and the ball rides onto it
`Document.add_primitive("ramp", (0, .5, 12), (3, 1, 6), "a_wood_regalley_v1v1")`, exported and installed by the
editor. The stage loaded. Mid-roll the ball sat on a raised wooden surface with visible side edges, narrower than
the lane (the ramp), so a sloped generated surface is solid and rollable. Not conclusive: the ramp used the lane's
own wood texture, which makes it hard to see. **Redo with a contrasting material and a side camera angle.** Restored
with `restore_files`, byte-identical.

## Test 9 (2026-12-04): PASS. Prefabs from other stages render, are textured and collide; removed geometry
Through the editor pipeline (`Document.add_prefab`, `remove_geometry`, `NativeBackend.export`, `install_files`) on
Classic: Tokyo's taxi (`tokyo/23/5`, turned 90° across the lane), Rome's column (`roman_v1v1/7/3`), SF 2099's fire
hydrant (`fire_h`), and `towers_front` removed. `level1.dat` grew to 2,550,832 bytes (original 2,500,000) and the
game loaded it without complaint, so packs may exceed their shipped size.
- The attract demo showed the yellow hydrant on Classic's lane, and in play the taxi and column showed with their
  own textures. The ball rolled up and over the low taxi, so that run didn't settle collision.
- Rerun with Tokyo's Sony building (`tokyo/8/6`, 7 × 13 units) across the lane: the ball rolled into the facade and
  stopped, and the roll ended **OUT OF TIME, 0 pins**. Cross-pack prefabs are solid.
Restored with `restore_files`; every installed `.dat`/`.enc` is byte-identical to the disc (the disc's unused
`level*.zip` files are never installed).

## Test 10 (2026-12-04): PASS. Ball skins
Through `NativeBackend.export` + `install_files` on Classic with a `BallSkin` (all six balls in `common.dat`).
- The game loads the re-written `common.dat` (30,817,759 bytes; original 30,500,000) without complaint.
- Attract mode and play both show the picture. A text picture reads upright and unmirrored, and with turn 35°
  it sits right of the finger holes, as the editor's preview shows.
- First run: the in-play ball (ball_c) was tinted purple by its material's emission colour; skins now zero the
  emission, and the second run showed true white/blue.
Restored with `restore_files`; every installed `.dat`/`.enc` is byte-identical to the disc.

## Test 11 (2026-12-04): Solid toggle PASS; moving the ball start FAILS
Through `Document.set_solid` / `set_node_edits`, `NativeBackend.export`, `install_files` on Classic: Tokyo's Sony
building (`tokyo/8/6`) across the lane at z = 15 with Solid unticked, and `real_ball` moved from z = 39.28 to 25.28.
- The ball rolled straight through the building and on into the pins: `flags_after[1]` bit 0 is the collision
  switch (see collision-research.md).
- The ball started at the usual spot: the opening view matched the default start pixel-for-pixel, although the
  installed level1.dat has real_ball at z = 25.28. The executable reads node position from matrices[0]
  (0x44D27D) and CBowlingBall's reset (vtable slot +0x24, 0x41C860) copies the placement node's world position
  (0x41CA72, flag +0x110 = placement field 5), so something later overrides it (candidates: the regalley_start
  fly-through camera, the saved start pose at +0x124, ResetBallPins 0x40A1E0). Open; the editor now says so.
Restored every install; all installed .dat/.enc files are byte-identical to the disc.

## Test 12 (2026-12-05): PASS. Moving the ball start
Cause of test 11's failure: each lane's opening fly-through (`anim_load <lane>_start ... flythru-cam`, e.g.
`RegAlley_start.gaf`) has a `real_ball` track holding the shipped start position in all 30 frames, and the game
plays it before every ball. `NativeBackend.export` now also rewrites held tracks of moved nodes in the lane's loaded
GAFs (`model/native_anims.py`; tracks that actually animate are left alone) and eases the fly-through camera onto
the new start (frame 0 unchanged, last frame shifted by the full move).
- First run with only the track rewritten: the ball started 14 units forward but the camera stayed behind the old
  start. Second run with the camera eased: the fly-through ends right behind the moved ball, the roll works, and
  the second ball starts at the moved point too.
Restored every install; all installed .dat/.enc/.gaf files are byte-identical to the disc.

## Test 13 (2026-12-05): ball start raised 3 units
Same pipeline as test 12, `real_ball` moved up 3 units. Rapid captures: the fly-through camera now finishes higher
(the eased camera), the ball appears at the raised start for under a second, then gravity drops it onto the lane,
and play continues normally. The ball is a physics object; a raised start needs something under it to stay up.
Restored only this test's backup; installed files byte-identical to the disc.

## Test 14 (2026-12-05): PASS. Rotated ramps collide once rotation is baked into the mesh
The user's Classic install had `box1` (an 8x2x2 shape) tilted 45° about X across the lane. As shipped by the editor
(rotation in the node matrix), a slow ball stopped against the slope and a fast ball sank into it and stuck; the
slope also rendered dark. Same file with only `box1` passed through `native_nodes.bake_rotations`
(mesh rotated, node matrix translation-only): the slope renders lit and a fast ball rolls up it and launches
off the top. Export now bakes edited/added nodes automatically. Why baking helps is still open: the ball uses the
RADIUS contact path, which reads the transformed normal (+0x38), so the mesh-local +0x28 normal first suspected
is not it (collision-research.md, "Rotated nodes"). One fast roll each way; repeat before relying on the cause. Restored only this test's backup; the user's
installed level1.dat is byte-identical to before.

## Test 15 (2026-12-05): PASS. Imported models render textured and collide; self-lighting needed
Pristine Classic plus two `NodeImport`s: a 3x1x0.6 OBJ wall (MTL + checker PNG) across the lane at z=20, and
Tokyo's `tokyo_tower` exported to GLB and imported in inches beside the lane. Both render with their pictures; a
straight roll stops against the wall (twice: as written and with **Flip faces**). Faces turned towards the player
rendered pitch black either way: Classic's lights are at the pin end and the template material had no emission, so
winding was not the cause. Three walls side by side with emission 0 / 0.4 / 1.0: 0 is black, 0.4 and 1.0 show the
checker. Imports now default to `NodeImport.glow = 0.4` (Classic's trees use 0.4), adjustable in the dialog and
Properties. Restored only this test's backups; the user's installed level1.dat / v5-regalleyscene1.enc checksums
match before.

## Test 16 (2026-12-05): PASS after fix. Big imported meshes must be split to render and collide
The user's Classic install (most original geometry removed, pins and ball start raised onto an imported
`WF9Fountain.dae`, 15,272 triangles in one mesh) showed only flat grey (the fountain's colour, 164,162,164) and the
ball never stood on the fountain. Pristine Classic + the same fountain as one mesh at z=22: screen-filling grey
garbage, the lane partly drawn, ball lost. Same fountain split into 11 meshes of ≤1,500 polygons / ≤1,800
positions / ≤5,000 UVs (`importers.split`, the retail per-mesh maxima): drawn correctly, the ball stops against
its base. The user's own scene with only the fountain swapped for the split version: drawn, pins stand on it, the
ball rests on it and rolls along it. Collision itself was never missing.
Pitfall that cost several runs: the user's installed `RegAlley_start.gaf` (ball start moved to z≈3) stays active
when a test installs only `level1.dat` + script, so test objects at z=12-30 were behind the camera. Install the
original fly-in GAF with any test that assumes the normal start. Restored only this test's backups; the user's
level1.dat, v5-regalleyscene1.enc and RegAlley_start.gaf checksums match before.

## Test 17 (2026-12-19): PASS. `lock_forward 0` makes the follow camera turn with the ball
Exe: the parameter reader stores `lock_forward` at game+0xF61 and copies it to the ball camera (+0x2D5) at each roll
(0x4044B8). The camera update (0x4021CE) skips its turning routine (0x401D20) while it is set. `camera_max_aforward`
is in degrees (×π/180 at 0x404537, camera +0x29C): the camera turns only while the heading difference is below it.
Shipped values: lock 1 in Classic/Ship/Tokyo, 0 in Forest (limit 10); common limit 5, Rome/SF 10.
In-game, Classic from the disc (level1.dat, script, RegAlley_start.gaf), the same diagonal roll (40 × dx 18, dy −25):
- lock 1: the camera slides sideways but keeps facing straight down the lane.
- lock 0, limit 90 and 30: the camera swings to the ball's heading; the lane rails cut diagonally across the view.
Quirk: with lock 0, before the first push the camera looks ~60–90° left, apparently aiming at the ball from where
Classic's fly-in ends, and swings back once the ball rolls. Restored only this test's backup; the user's level1.dat,
v5-regalleyscene1.enc and RegAlley_start.gaf checksums match before.

## Test 18 (2026-12-19): camera wrap patch runs in-game; turning logic verified in an emulator
Cause (exe): the ball camera keeps its yaw (+0x298) as a plain angle and steps it toward the ball's heading
(-π..π from atan-style math at 0x401E3A-0x401EC4) with no wrap, so a heading crossing straight backwards jumps
±2π and the camera swings back the long way. The `camera_max_aforward` check (0x401EDB) is on the heading itself.
`hbtools.exe_patch.seamless_camera`: 0x401EEE jumps to a cave in `.ray` (0x570E80, after the import table) that
wraps the yaw into -π..π and replaces the heading with yaw + the shortest turn, then runs the original code.
`tests/test_exe_patch.py` runs the real step in `unicorn`: 170° → heading −170° goes to 178.6° (original: 161.4°),
small turns are unchanged, a ball circling 400 frames never swings back. In-game (Classic, lock 0, limit 360,
99 s timer, patched exe): the game runs normally and the camera turns with the ball; scripted mouse input never
drove the ball through a clean full circle, so the wrap itself was not seen on screen. A first build of the patch
wrote a 20-byte-short exe (the game still ran); the test now checks size and exact revert. Restored the user's exe
and Classic files (checksums match before).

## Test 19 (2026-12-19): PASS. The `xinput` exe patch lets a controller's left stick roll the ball
Exe: the game reads the trackball as a DirectInput mouse in buffered mode. 0x43DD10 (called once a frame from the
main loop at 0x43BFC8) sums the buffered x/y/z motion into an int[3] that 0x437DE0 applies. The patch jumps from
the function's epilogue (0x43DD97) to code in the `.text` padding (0x4960D0) that loads XInputGetState once (game's
own LoadLibraryA/GetProcAddress; the pointer is cached in `.ray` at 0x570F40, 1 = unavailable) and adds controller
1's left stick (dead zone 7849, /1024, so up to 31 counts per frame; up = forward) to that total.
`tests/test_exe_patch.py` runs it in `unicorn` with a fake XInputGetState (directions, dead zone, no controller,
no XInput). In-game, with no physical pad: a virtual Xbox 360 pad (`python-evdev` uinput, 045e:028e). A probe exe
under the game's Wine prefix read it through xinput1_3 (stick up = +Y). Classic from the disc, exe with only the
`xinput` patch: stick fully forward, no mouse input, sent the ball down the lane into the pins (9 down) in about
1.5 s; stick forward + right rolled it diagonally right off the lane. Restored the user's exe (camera patch) and
Classic files (checksums match before).

## Test 20 (2026-12-19): PASS. Controller stick by time, comparable to the mouse (xinput patch version 2)
The user found version 1 (per frame, up to 31 counts) far too strong: the game evidently runs at a high frame rate,
so a per-frame push scales with it. Version 2 adds the stick by elapsed time (timeGetTime, capped at 50 ms a frame,
remainders kept): full tilt beyond the dead zone = `STICK_SPEED` 600 counts/s. Emulator: 60 and 240 fps give the
same 600 counts/s. In-game (Classic, exe with only the `xinput` patch, virtual pad): 1.7 s of full stick (~1,000
counts) and a mouse roll of 1,000 counts over ~1 s left the ball at about the same place down the lane at the same
times. An exe with version 1 is recognised, updated (Game menu shows "Update Available"; the patcher offers an
update) or removed. Restored the user's exe (camera + xinput 1) and Classic files (checksums match before).

Update (2026-12-19): the user asked for twice the speed; `STICK_SPEED` is now 1,200 counts/s (xinput version 3;
versions 1 and 2 are recognised and updated). Checked in the emulator, not re-run in-game.
Update (2026-12-19): 1,500 counts/s forward/back and 2,250 sideways (`STEER_SPEED`, more responsive steering) at
the user's request: xinput version 4; versions 1-3 are recognised and updated. Emulator only.
