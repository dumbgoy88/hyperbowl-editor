<img src="assets/icon.svg" width="64" height="64" alt="">

# HyperBowl Editor

**The first level editor for HyperBowl, a 1999 arcade bowling game, plus a one-command way to play it on Linux.**
Move the castle, rebuild the lane, drop a stone tower in front of the pins, and bowl on it in the real game a
minute later.

![The editor with HyperBowl's Classic lane open and the pin rack selected](docs/images/editor.jpg)

## Latest updates

- **2026-12-22 23:18 EST** · **Bug and usability sweep.** Clearer toolbar, Install & Play always in view (F5), W/E/R tool keys, a Help
  menu (F1), and lanes that open behind the ball. Fixes for lost autosaves, pasted text damaging scripts, incomplete
  Delete and Restore Originals, and more: [full list](docs/progress/sweep-2026-12.md). If it causes trouble:
  [how to go back](docs/ROLLBACK.md).

- **2026-12-19 22:06 EST** · **Editor v0.2.0.** [Linux AppImage](https://github.com/dumbgoy88/hyperbowl-editor/releases/tag/v0.2.0)
  with everything above: model import, the turning camera, and the game patches in the *Game* menu.

- **2026-12-19 22:01 EST** · **Download the patches.** [HyperBowl Patches 1.0](https://github.com/dumbgoy88/hyperbowl-editor/releases/tag/hyperbowl-patches-1.0):
  one Windows program that adds seamless camera turning and controller support.

- **2026-12-19 21:58 EST** · **One patcher for everything.** `HyperBowl-All-Patches-Patcher.exe` (from `tools/patcher`)
  adds seamless camera turning and controller support in one go, updating older versions.

- **2026-12-19 21:48 EST** · **Controller tuning.** Full stick is 1,500 mouse counts a second forward and back, and
  steering is more sensitive (2,250 sideways). The editor and the patcher update earlier versions.

- **2026-12-19 21:39 EST** · **Controller twice as fast.** Full stick is now 1,200 mouse counts a second (was 600).
  The editor and the patcher update earlier versions.

- **2026-12-19 21:32 EST** · **Controller speed fixed.** The stick now rolls the ball like a steady mouse movement,
  the same at any frame rate (it was far too strong). The editor and the patcher update the first version.

- **2026-12-19 21:17 EST** · **Controller support.** *Game → Controller Support* (or `HyperBowl-Controller-Patcher.exe`
  from `tools/patcher`) lets the left stick of an Xbox-style controller roll the ball like the trackball. Checked
  in-game with a virtual controller.

- **2026-12-19 20:45 EST** · **Stand-alone camera patcher.** `tools/patcher` builds a 9 KB Windows program that gives
  any player's original `Hyperbowl_unpacked.exe` seamless camera turning (and removes it again).
  [Download it](https://github.com/dumbgoy88/hyperbowl-editor/releases/tag/camera-patcher-1.0); details in
  [tools/patcher/README.md](tools/patcher/README.md).

- **2026-12-19 20:09 EST** · **Seamless camera turning.** *Game → Seamless Camera Turning* patches the game so a
  camera that turns with the ball keeps turning smoothly all the way round, instead of swinging back at straight
  backwards. Reversible; the original exe is kept.

- **2026-12-19 19:48 EST** · **Camera that turns with the ball.** Stage Settings → *Camera turns with the ball* lets
  the follow camera swing left and right with the ball (as on Yosemite), with a *Camera turn limit* in degrees.
  Checked in-game.

- **2026-12-19 19:12 EST** · **OBJ textures from TrenchBroom exports.** When an OBJ points at a renamed or moved `.mtl`,
  the import uses the one beside it. Materials with no texture line find their picture by name (`qtex/Q1EX_026` → `Q1EX_026.png`),
  and TrenchBroom’s pixel-unit texture coordinates (written when it couldn’t load the textures) are scaled back to the picture size.

- **2026-12-10 22:50 EST** · **Join pieces exactly.** Snap corners together, move along a tilted piece’s local axes,
  choose a rotation increment, or rotate and scale around a picked hinge.

- **2026-12-10 22:42 EST** · **Four editor tools.** Jump between edits in Undo History, save named camera views,
  measure clearance and grade between surfaces, and check the drop below the ball start in Problems.

- **2026-12-10 22:37 EST** · **Roadmap: editor quality of life.** [The plan](docs/PLAN-editor-qol.md) lists what good
  editors have that this one doesn't yet, from a spline track tool to camera bookmarks. Also new: set the **fly
  speed** in the toolbar or with the wheel while flying.
- **2026-12-10 22:26 EST** · **Portable Linux editor.** [Download the AppImage](https://github.com/dumbgoy88/hyperbowl-editor/releases/latest): one file, no Python or Qt install needed. See [Linux AppImage](#linux-appimage).
- **2026-12-05 15:25 EST** · **Big imported models now work in-game.** A model of thousands of polygons in one
  piece broke the game's drawing (a grey screen) and the ball fell through it. Imports are now cut into pieces no
  bigger than the game's own largest meshes; a 15,000-polygon fountain then draws correctly and the ball rolls on
  it. Re-install a stage that has big imports to get the fix.
- **2026-12-05 14:42 EST** · **Import 3D models.** **File → Import Model…** (Ctrl+I) brings in models from Blender,
  SketchUp, Maya and others: OBJ (+MTL), glTF/GLB, FBX (binary), COLLADA (.dae), STL and PLY, with their textures and
  colours. Pick the file's units and up axis while a preview shows it next to a real pin and ball. **File → Export
  Scale Reference** saves the game's own ball and a rack of pins (GLB or OBJ) to model against: 1 game unit is about
  10 inches. Verified in-game: imported models are textured and the ball collides with them.
- **2026-12-05 01:19 EST** · **Texture picker.** **Choose Texture…** on a shape (and **Ball Skin → Choose Picture…**)
  opens a thumbnail browser of every game texture, from this lane, the shared bowling set and all other lanes, plus
  your own pictures: a **Textures** folder in the game install (`~/Games/Hyperbowl/Textures`) and any folders you
  add. Searchable; **Browse File…** for anything else.
- **2026-12-05 01:02 EST** · **Each shape its own picture.** Select a box, plane, ramp or cylinder and press **Choose
  Picture…** in Properties: only that shape changes (it gets a private copy of its material), with an option to
  stretch the picture over each face like a poster instead of repeating it.
- **2026-12-05 00:05 EST** · **Move where the ball starts.** Select `real_ball` and move it: the ball now starts there in
  the game, for every ball. The lane's opening fly-through had been pinning the start in place; the editor now
  rewrites it on Install and eases the camera so the fly-through ends right behind the ball (checked in-game).
- **2026-12-04 23:56 EST** · **Solid toggle, better shapes.** Untick **Solid** in Properties and the ball rolls straight
  through an object (checked in the real game). Shape textures now repeat instead of stretching, scaling a shape
  resizes it, and duplicated shapes are independent. Lights are labelled and no longer look like boxes, and the
  ball's start point shows the real ball.
- **2026-12-04 23:09 EST** · **Ball skins and two-axis scaling.** **Edit → Ball Skin…** wraps any picture around the
  player's ball: once or twice around, keeping its proportions, with a Turn slider and a preview of your aiming
  view. Checked in the real game: the picture shows upright and in true colours on every lane. The Scale gizmo
  has handles between each pair of axes to grow two at once, and **S** in the 3D view takes Shift+X/Y/Z for
  "the other two". Fixed a crash when pressing Enter in a Properties number box.
- **2026-12-04 22:44 EST** · **Blank maps, copy/paste, mouse scaling.** The editor now starts on a blank map
  (Classic's lane, gutters, pins and ball, no scenery); **File → New Blank Map** (Ctrl+N) makes another and
  **New Map from Lane…** (Ctrl+Shift+N) starts from a full lane. **Open** (Ctrl+O) also opens the game's lane files.
  **Ctrl+C / Ctrl+V** copy objects and paste them where the mouse points. Scaling is by mouse: drag the Scale gizmo's
  centre square to grow or shrink evenly, or press **S** in the 3D view and move the mouse (X/Y/Z lock an axis,
  click applies, Esc cancels). Fly-mode mouse look is no longer inverted.
- **2026-12-04 12:16 EST** · **Prefabs from every lane.** A new *Prefabs* panel holds 83 props from all six lanes
  plus the bowling set, each with a textured thumbnail: Tokyo Tower, taxis, cable cars, Roman columns and statues, the
  ship's cannon and wheel, redwoods, a fire hydrant, the winner's trophy. Drag one onto the lane and it lands on the
  surface under the cursor. Checked in the real game: a building from Tokyo placed across Classic's lane stops the
  ball. *Browse game files* lists every model in every pack. New editing helpers:
  - **Duplicate Array** (Ctrl+Shift+D) copies something in a row.
  - **Drop to Floor** (End) lowers the selection onto the surface below it.
  - **Delete** now removes original lane pieces from the game too, and you can restore them.
  - **Grid size** is adjustable, and snapping follows it.
  - The editor now hides back faces the way the game does, as well as autosave with crash recovery, view presets
    (Ctrl+1/3/7), hide/isolate (H, Shift+H, Alt+H) and an Outliner search box.
- **2026-12-03 23:21 EST** · **Public release.** One-command Linux install (`./install.sh`) and this README.
- **2026-12-03 22:20 EST** · **Build new shapes.** Box, ramp, plane and cylinder primitives, solid in-game.
- **2026-12-03 20:58 EST** · **Duplicates and texture swaps** checked in the real game, including collision.

## Wait, what's HyperBowl?

HyperBowl is bowling as arcade spectacle. It debuted in **1999 at the Sony Metreon in San Francisco** as an arcade
attraction, where you steered with a **real bowling ball** used as a giant trackball. The studio behind it, spun
off from Sony Development, became **Hyper Entertainment**, which brought the game home as *HyperBowl Arcade
Edition* for Windows (2001–2002).

You don't just throw the ball and watch. **You drive it the whole way down**, pushing it forward with the mouse and
steering it around whatever each lane throws at you, with **a clock ticking on every roll**.

| Lane | What you're up against |
|---|---|
| **Classic** | Bowling as you know it, inside a stone castle under a galaxy sky. Beat the clock to the pins. |
| **Pins of Rome** | Roll around ancient artifacts and down the ruins of a Roman aqueduct, past crumbling walls and "pesky flowers". |
| **Yosemite** | Over the river and through the woods, with real flowing water. |
| **High Seas** | A lane on a **rocking ship**, with **cannonballs** in play. |
| **San Francisco 2099** | A future SF with **cable cars**, and a hill so steep the manual has a tip just for reaching the top. |
| **Tokyo** | The Tokyo Tower, Ginza, highway traffic, and a **bullet train** crossing the bridge. |

The game was never meant to be modded. Its lanes live in an undocumented binary format (IZware GameExchange,
compiled into `levelN.dat` packs) plus encrypted scene scripts. In over 25 years nobody had published a way to read
them, let alone change them. This project does both.

---

## Quick start (Linux, no experience needed)

You need an internet connection and about 2 GB of free disk space. Everything happens in a terminal, but you
only type two things.

**1. Get this project.** Click the green **Code** button at the top of this page, then **Download ZIP**, and unzip
it somewhere (your home folder is fine). *Or*, if you have git: `git clone https://github.com/dumbgoy88/hyperbowl-editor.git`

**2. Open a terminal in that folder.** In most file managers: right-click inside the folder and choose
*Open in Terminal*. Then type:

```sh
./install.sh
```

The installer then does everything on its own:

1. **Checks** for Wine (it runs Windows games on Linux) and a few small tools. If any are missing, it shows the
   exact command for your distro (Ubuntu/Mint/Pop!_OS, Debian, Fedora, Arch/CachyOS/Manjaro, openSUSE) and offers to
   run it. Say yes and type your password.
2. **Downloads the game** (about 600 MB) from the [Internet Archive](https://archive.org/details/hyperbowl-arcade-edition)
   and the DRM-free executable from [Raymonf/HyperBowl-unpacked](https://github.com/Raymonf/HyperBowl-unpacked). It
   checks both against known-good fingerprints, so a broken or tampered download is caught.
3. **Installs** it into `~/Games/Hyperbowl` in its own private Wine folder. Your other Wine games aren't touched.
4. **Sets up the editor** (it downloads Qt for Python, about 300 MB, once).
5. **Adds "HyperBowl" and "HyperBowl Editor" to your app menu.**

**3. Play.** Open **HyperBowl** from your app menu. Move the mouse **forward** to roll and **left/right** to steer.
The arrow keys change ball sensitivity, and ESC pauses or quits.

> **Already have the CD image?** `./install.sh --iso /path/to/HyperBowl.iso` skips the download.
> Other options: `./install.sh --help`.

### If something goes wrong

| Problem | Fix |
|---|---|
| `Permission denied` when running `./install.sh` | Run `chmod +x install.sh run-editor.sh`, then try again. |
| Arch-based distro: `wine` not found when installing packages | Enable the `[multilib]` section in `/etc/pacman.conf`, run `sudo pacman -Syu`, then `./install.sh` again. |
| Download stopped halfway | Just run `./install.sh` again. It resumes. |
| Black screen or wrong size in fullscreen | Play in a window instead: `HB_WINDOWED=1 ~/Games/Hyperbowl/play-hyperbowl.sh` |
| Start over from scratch | Delete `~/Games/Hyperbowl` and run `./install.sh` again. |

### Wine setup

The installer handles Wine for you. Nothing extra (winetricks, DXVK, Proton) is needed, and it's good to know
what it set up:

- The game has its **own Wine folder** at `~/Games/Hyperbowl/prefix`. To change Wine settings for HyperBowl only:
  `WINEPREFIX=~/Games/Hyperbowl/prefix winecfg`
- The menu entry runs `~/Games/Hyperbowl/play-hyperbowl.sh`. If [gamescope](https://github.com/ValveSoftware/gamescope)
  is installed, it plays fullscreen, with the game's 800×600 picture scaled to your screen. Otherwise, or with
  `HB_WINDOWED=1`, it plays in an 800×600 window.
- It's a 2001 DirectX game (DirectDraw, DirectInput, DirectSound). Wine's built-in graphics layer runs it; DXVK
  does nothing for it. Any current Wine release works.
- To see Wine's error messages, run it from a terminal: `WINEDEBUG=err+all ~/Games/Hyperbowl/play-hyperbowl.sh`

### Lag or a bad frame rate

Try one fix at a time from a terminal by putting it in front of the command, e.g.
`HB_WINDOWED=1 ~/Games/Hyperbowl/play-hyperbowl.sh`. When something helps, make it permanent: add it as an `export`
line (e.g. `export WINE_D3D_CONFIG="csmt=0"`) near the top of `~/Games/Hyperbowl/play-hyperbowl.sh`, so the app menu
entry uses it too.

| Problem | Try |
|---|---|
| The ball reacts late to the mouse | Turn off vsync. AMD/Intel: `vblank_mode=0`; NVIDIA: `__GL_SYNC_TO_VBLANK=0`. |
| Still laggy | `WINE_D3D_CONFIG="csmt=0"` turns off Wine's graphics thread, which can save a frame of delay (the frame rate may drop a little). |
| Laggy only in fullscreen | Play in a window (`HB_WINDOWED=1`). Or, in `play-hyperbowl.sh`, add `--immediate-flips` to the `gamescope` line (lower delay, some tearing possible). |
| gamescope prints *No CAP_SYS_NICE … Performance will be affected* | `sudo setcap 'CAP_SYS_NICE=eip' "$(command -v gamescope)"` lets it run at high priority. |
| Low or uneven frame rate | `WINE_D3D_CONFIG="renderer=vulkan"` uses Vulkan instead of OpenGL. To combine it with the fix above: `WINE_D3D_CONFIG="renderer=vulkan,csmt=0"`. |
| Very low frame rate whatever you try | Wine may be drawing in software. Check that your graphics drivers are installed, including the 32-bit ones (Arch: `lib32-mesa`, or `lib32-nvidia-utils`). |
| Stutters on a laptop | Plug it in, and if you have [GameMode](https://github.com/FeralInteractive/gamemode): `gamemoderun ~/Games/Hyperbowl/play-hyperbowl.sh` |
| The ball moves too much or too little | Left/Right arrow keys change ball sensitivity in the game. Setting your desktop's mouse acceleration to *flat* makes rolls more predictable. |

---

## The editor

Open **HyperBowl Editor** from your app menu (or run `./run-editor.sh`), then:

1. The editor starts on a **blank map** (Classic's lane, gutters, pins and ball; scenery removed). **File → New Blank Map** (Ctrl+N) makes another; **File → New Map from Lane…** (Ctrl+Shift+N) → pick a lane (e.g. *Classic*). The installed game folder is used automatically; "Other Data folder…" picks another.
2. **Look around:** Alt + left-drag to orbit, middle-drag to pan, the wheel to zoom. Hold the right mouse button and
   use WASD to fly (Q/E down/up; Shift faster, Ctrl slower). Turn the wheel while flying, or type
   a value in the toolbar's **Fly** box, to set the fly speed. It's remembered. **F** frames the selection, Ctrl+7/1/3 look from the top/front/side, and **H**
   hides the selection (Shift+H isolates it, Alt+H shows everything again).
3. **Change something:** click a tower and drag the arrows, or use **Add → Box** and put it on the lane.
4. **Install & Play** (top right, or F5). The editor backs up the game's files, installs your lane, and starts HyperBowl.
   **Game → Restore Originals** puts everything back.

With **Move** active, hold **V** as you start a left drag on the selection or its gizmo. Release over another
piece’s vertex to join the two marked corners. **L** toggles local axes for Move and Scale. **W**, **E** and **R** pick Move, Rotate and Scale. The angle beside
**Grid** sets the rotation increment for **Snap** or **Shift**. Choose **Selection centre** or **Each origin**
in the pivot menu, or press **P** (or pick **Custom point**) and click a surface for a custom pivot. Hold **V** during that click to pick a
vertex. To clear the point, change pivot modes or press **P**, then **Esc**. **F1** lists every shortcut.

**M** activates Measure. Click two surfaces and press Esc to clear the ruler.

In the viewport, Ctrl+Alt+1–9 saves a camera bookmark and Alt+1–9 recalls it.

Open **View → Panels → Undo History** and click a row to jump to that edit. Click the ball-start row in **Problems** to select the spawn point.

Everything is undoable (Ctrl+Z), and **File → Save Project** keeps your work in a `.hbproj` file. Unsaved work is
autosaved every 90 seconds, and the editor offers to recover it after a crash.

### What you can do

- **Fit track sections together.** Match a pair of vertices, move along the active piece’s axes, or tilt a ramp around its entry edge in repeatable angular increments.

- **Save named camera views.** View → Bookmarks lets you recall, rename or delete views stored with the project.
- **Measure clearances and grades.** Read distance in units, inches and ball diameters, plus rise, run and slope. The ruler identifies the ball model or fallback scale reference.
- **Check the ball start.** Problems identifies the first solid surface below the ball centre, including hidden level geometry, and warns about non-solid surfaces or missing ground.
- **Review edit history.** The Undo History dock lists undoable commands in order.

Game-tested editing features ([test log](docs/progress/ingame.md)):

- **Move level geometry.** The Outliner's *Lane pieces* group lists the lane's parts (towers, lane, walls, pin
  rack…). Click one, or click it in the 3D view, and use the Move/Rotate/Scale handles, or type values in
  Properties. Moved pins keep their physics and scoring.
- **Edit single pieces.** Properties → *Expand into parts* splits a group, e.g. the pin rack into ten pins.
  *Collapse to parent* merges it back (only while none of its parts are moved).
- **Place props from any lane.** The *Prefabs* panel (left, next to Assets) shows the curated props of all six lanes
  with thumbnails. Pick a stage or search, then drag a prop into the 3D view (it lands on whatever surface is under
  the cursor), or select it and press *Place*. *Browse game files* in the stage list opens every model in every
  pack, if you want something that isn't in the catalog.
- **Duplicate anything.** Ctrl+D copies the selected part in place and selects the copy so you can drag it out.
  **Edit → Duplicate Array** (Ctrl+Shift+D) makes a whole row of copies with a step offset and rotation (fences,
  columns, pin gauntlets). Copies render, and **the ball collides with them**.
- **Remove original pieces.** Delete on an original part removes it from the game. Its name stays, so the lane's
  scripts keep working. The Outliner shows it struck out, and *Restore geometry* in Properties brings it back.
- **Solid or not.** The big switch at the top of Properties says whether the ball and pins bump into the selected
  part (green **SOLID**) or roll straight through it (orange **NOT SOLID**, like the game's trees and water). Click
  it to flip. Non-solid parts show in orange italics in the Outliner.
- **Put things down neatly.** **End** drops the selection onto the surface below it. The toolbar's grid size is
  also the snap step (turn on *Snap*, or hold Shift while dragging). *Reset transform* puts a part back where the
  game had it.
- **Build new shapes.** The *Add* menu puts a **box, ramp, plane or cylinder** where you're looking (Ctrl+Shift+B /
  R / P / Y). Properties → *Shape* sets its size in world units and its material. Shapes are solid in-game.
- **Swap textures.** Selecting a part lists its textures in Properties. *Replace…* imports any image (resized to the
  original texture's size), and *Revert* undoes it.
- **Tune the lane.** The *Stage Settings* tab (next to Properties) has the roll time limit, trackball force, ball
  speed, gutters, gravity, bounciness and friction. Values marked `*` are educated guesses that haven't been
  confirmed in-game yet.
- **Game objects.** Select Pin1, Bowling_Ball and so on in the Outliner to see their object, placement and physics
  settings with readable names. *Show in viewport* jumps to where they sit in the level.

The 3D view needs OpenGL 3.3 (any GPU from the last decade). Without it, the script, Outliner and Properties still work.

---

### Linux AppImage

**Download:** grab `HyperBowl_Editor-x86_64.AppImage` from the
[latest release](https://github.com/dumbgoy88/hyperbowl-editor/releases/latest), `chmod +x` it, and run it.

To build it yourself on x86-64 Linux, build from the repository root with Bash, Python 3, curl and GNU core utilities.
The first build downloads checksum-pinned tools and wheels. Later builds reuse `.appimage-cache/`.

```sh
./tools/linux/build-appimage.sh
./dist/HyperBowl_Editor-x86_64.AppImage
```

Copy the AppImage to another x86-64 Linux desktop with glibc 2.28 or newer, X11 or Wayland,
and host graphics drivers. If needed, give the file execute permission with `chmod +x`.
Use `--appimage-extract-and-run` on systems without FUSE. The portable editor reads the game
folder saved by `install.sh`, or you can set `HB_GAME_ROOT` to the game folder.

**New release:** push a version tag (`git tag v0.2.0 && git push origin v0.2.0`). GitHub Actions builds the
AppImage, checks that it starts, and publishes it as a release. **Actions → AppImage → Run workflow** makes a test
build without releasing it.

## What's planned

**Done:** all game formats read and written byte for byte · 3D editor · moving, splitting and duplicating level
geometry · prefabs from every lane · removing original pieces · new shapes (box, ramp, plane, cylinder) · texture swapping · gameplay tuning · one-click install & play
with automatic backups · one-command Linux install · 3D model import · ball skins · adjustable fly speed · AppImage.

**Next: editor quality of life** ([full list](docs/PLAN-editor-qol.md)):
1. **Quick wins** (in progress): a ruler that measures in ball widths and slope · camera bookmarks · an undo
   history panel · a check for solid ground under the ball start before you launch.
2. **Joining pieces exactly**: snap a corner onto another piece's corner, move along a piece's own axes, and rotate
   around a chosen hinge point.
3. **Spline track tool**: draw a curve, set width and banking, and get a ramp, rail, half-pipe or tube along it.

**After that:** props along a path · snap-together track pieces · mirror across the lane · collision view ·
true top/side views · opening-shot preview · play from here · saved obstacle kits · "Edit in Blender" · the
engine's limits (draw distance, level size, triangle budget) · vertex and face editing · verifying the remaining
`*` settings.

Roadmaps: [editor quality of life](docs/PLAN-editor-qol.md) · [models and geometry](docs/PLAN-models-geometry.md).

---

## For developers

Working on this with Claude Code? Start with [docs/WORKING-WITH-CLAUDE.md](docs/WORKING-WITH-CLAUDE.md). Something broke?
[docs/ROLLBACK.md](docs/ROLLBACK.md).

- **Format specs:** [`docs/format-dat.md`](docs/format-dat.md) (level packs), [`docs/format-scene.md`](docs/format-scene.md)
  (scene scripts), [`docs/format-misc.md`](docs/format-misc.md) (images, recordings, fonts, GX text).
- **Python tools:** `tools/hbtools` (`python -m hbtools.dat|scene|misc …`, run with `PYTHONPATH=tools`). Editor:
  `editor/hbeditor`.
- **Tests:** `.venv/bin/python -m pytest -q tests/`. The tests that compare against real game files run when the
  game is installed (or `HB_DATA` points at its `Data` folder).
- **Picking up the work:** start with [`HANDOFF.md`](HANDOFF.md).

## Credits

- **Hyper Entertainment** made HyperBowl. **Technicat** keeps it alive with a licensed Unity remake and also
  distributes the original Arcade Edition ([itch.io](https://technicat.itch.io/hyperbowl)).
- **Raymonf** made the [DRM-free executable](https://github.com/Raymonf/HyperBowl-unpacked) that lets the game run on modern systems.
- The **Internet Archive** preserves the [CD image](https://archive.org/details/hyperbowl-arcade-edition).
- Built with Claude and Codex.

This repository contains **no game files**. HyperBowl is a trademark of Hyper Management Inc. This is an unofficial fan
project.
