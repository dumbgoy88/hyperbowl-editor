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
- **Open Game Stage** takes the original PC game's Data directory and a shipped stage slot. The editor validates the script with the common definitions and previews static loaded models from `levelN.dat` and `common.dat`. Native placements refer to pack markers. Edit those references in the Properties or Stage Script docks. Native pack authoring and animated previews are pending.
- **Install & Play** validates an opened game stage, backs up its affected Data files, writes the encoded stage script, then launches the configured game. Set the Data folder and script under **File → Preferences**. Use **Game → Restore Originals** to restore the latest backup for that installation. The editor's procedural template exports as editable demo text.

The viewport asks Qt for OpenGL 3.3 core. On systems without a usable context, the script, Outliner, and Properties remain available.

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=editor:tools .venv/bin/python -m pytest -q tests/test_hbeditor.py
```

The rendering test skips when Qt cannot create a GL context. See [the editor handoff](docs/progress/editor.md) for the format adapters and remaining integration work.
