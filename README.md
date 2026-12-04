<img src="assets/icon.svg" width="64" height="64" alt="">

# hyperbowl_editor

Created in [T3 Code](https://t3.codes).

## Run the desktop editor

From the repository root on Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHONPATH=editor:tools .venv/bin/python -m hbeditor
```

The editor starts with a procedural lane, ten pins, and a ball. Drag an asset into the viewport or double-click it to place it at the origin. Select items in the Outliner or click them in the viewport. Use Ctrl or Shift to extend the selection, Ctrl+D to duplicate, and Ctrl+Z to undo. The Properties dock and Stage Script share the same undo history.

- **Navigate** with Alt + left drag to orbit, middle drag to pan, and the wheel to zoom. Hold the right mouse button and use WASD to fly. Q and E descend and ascend. Press F in the viewport to frame the selection or Home to frame the stage.
- **Transform** with the Move, Rotate, and Scale handles. Enable Snap or hold Shift during a drag. The view supports textured, solid, and wireframe rendering.
- **Save Project** writes a `.hbproj` with the stage text, camera, selection, and dock layout. Open a saved project from the menu or pass its path to `python -m hbeditor`.
- **Open Game Stage** takes the original game's Data folder and a stage slot. Use the *installed* Data folder
  (`~/Games/Hyperbowl/prefix/drive_c/Hyper Entertainment/HyperBowl Arcade Edition/Data`) or the disc copy.
- **Install & Play** validates the stage, backs up every Data file it will replace, writes the stage script and
  (if you changed geometry or textures) `levelN.dat`, then launches the game. **Game → Restore Originals** puts the
  backed-up files back. Set paths under **File → Preferences**.

### Editing a real stage

Everything below was checked in the real game (see `docs/progress/ingame.md`).

- **Move level geometry.** The Outliner's *Level geometry* group lists the stage's parts (towers, lane, walls, pin
  rack…). Click one (or click it in the viewport) and use the Move/Rotate/Scale handles or type values in Properties.
  Moved pins keep their physics and scoring.
- **Edit single pieces.** Properties → *Expand into parts* splits a group (e.g. the pin rack into ten pins).
  *Collapse to parent* merges it back (only while none of its parts are moved).
- **Add objects.** Ctrl+D duplicates the selected part; the copy appears in place and is selected so you can drag it
  out. Copies render and collide in-game. Delete removes copies (original level geometry can't be deleted, because
  the game's scripts refer to it by name).
- **Add shapes.** The *Add* menu puts a box, ramp, plane or cylinder at the camera's focus point (Ctrl+Shift+B / R /
  P / Y). Properties → *Shape* sets its kind, size in world units and material. Shapes are solid in-game.
- **Swap textures.** Selecting a part lists its textures in Properties; *Replace…* imports any image (resized to the
  original texture's size), *Revert* undoes it. Materials shared by every stage (common.dat) aren't editable here.
- **Tune gameplay.** The *Stage Settings* tab (next to Properties) lists the stage's tuning values with plain names:
  roll time, trackball force, ball speed, gutters, gravity/bounciness/friction… Values the stage doesn't set show
  *common*; editing one adds an override, ↺ removes it. Values marked `*` are inferred and not yet verified in-game.
- **Game objects.** Selecting an object in the Outliner (Pin1, Bowling_Ball…) shows its object, placement and physics
  lines together with readable names. *Show in viewport* selects the level node the object sits on.
- Everything is undoable and lands in the *Stage Script* view too. Save Project (`.hbproj`) keeps all edits,
  including imported textures.

The viewport asks Qt for OpenGL 3.3 core. On systems without a usable context, the script, Outliner, and Properties remain available.

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=editor:tools .venv/bin/python -m pytest -q tests/test_hbeditor.py
```

The rendering test skips when Qt cannot create a GL context. See [the editor handoff](docs/progress/editor.md) for the format adapters and remaining integration work.
