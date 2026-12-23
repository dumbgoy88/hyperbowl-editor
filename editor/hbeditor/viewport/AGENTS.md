# Guide: 3D viewport

Git rules and setup: root `AGENTS.md`, `HANDOFF.md`. Edits go through `Document`; see `../model/AGENTS.md` for its rules.

| File | Purpose |
|---|---|
| `widget.py` | `GLViewport`: input, modes, drags, drops, overlays. `Viewport`: toolbar around it |
| `gizmo.py` | Handle shapes, hit testing, `Drag` (pure maths, easy to test) |
| `renderer.py` | OpenGL 3.3 core drawing and colour-ID picking |
| `raycast.py` | CPU ray casts: surface drops, Drop to Floor, `VertexPicker` |
| `camera.py`, `measure.py` | Camera/`transform` maths, pose strings; ruler |

## Rules
- Y is up. Poses are `T · Rz · Ry · Rx · S` in degrees. `camera.transform` and `native_nodes.pose_matrix` must agree.
- The viewport draws `Document.instances()` with pivot-relative meshes. Front faces are GL_CCW (`Renderer.cull`).
- Drawing, picking, handles and framing must share `GLViewport.visible_items`, so hidden things can't be clicked.
- A drag previews without touching the document, then commits **one** undo step.
- W/E/R/M pick a tool (only when not flying). A right-click cancels a drag.
- Frame All skips `backdrops()` (sky, sea); lanes open with `view_start()`, behind the ball.
- Move and Scale have world and local axes (L). Local uses the last individually selected piece. P sets a
  session-only pivot; holding V snaps to a visible vertex within 12 logical px. Measure (M) is unsnapped.
- Nodes with no geometry are marked `(empty)` and hidden unless selected or View → Show Empty Points is on.
- Set VBO offsets with the raw GL attribute function: Qt may create an EGL context, where PyOpenGL's GLX path fails.
- Offscreen Qt may have no OpenGL, so a skipped GL test there is normal. After drawing changes, check the real editor
  with `tools/offscreen.sh` + `tools/editor_shot.py`.

## Tests
`test_viewport_qol`, `test_joining`, `test_copy_paste_scale`, `test_bake_rotations`, and the GL test in `test_hbeditor`.
Logs, if needed: `docs/progress/qol-snap-pivot.md`, `qol-quick-wins.md`, `viewport-qol.md`.
