# Guide: docks, dialogs and menus

Git rules and setup: root `AGENTS.md`, `HANDOFF.md`. Edits go through `Document`; see `../model/AGENTS.md` for its rules.

| File | Purpose |
|---|---|
| `window.py` | `MainWindow`: builds docks, menus, shortcuts |
| `workflow.py` | New/open/save, autosave and recovery, install/restore, preferences, game paths |
| `inspector.py` | Properties dock (script fields, level nodes, shapes, imports, textures) |
| `outliner.py`, `prefabs.py` | Scene tree; Prefabs dock |
| `script.py`, `settings.py` | Script editor; Stage Settings dock |
| `model_import.py`, `texture_picker.py`, `ball_skin.py` | Dialogs |
| `theme.py` | Palette |

## Rules
- Views hold no level data. They call `Document` methods and refresh from its signals (`changed`, `reset`,
  `textures_changed`, `selection_changed`).
- **Never delete a widget while it is handling its own event.** Pressing Enter in a number box rebuilds the panel, so
  swap panels with `Inspector.replace_panel` (`deleteLater`) and defer list/tree rebuilds. This caused real crashes.
- Property names, types and labels come from `model/schema.py`. Don't hard-code them in widgets.
- Settings marked `*` in Stage Settings are inferred, not confirmed in-game.
- New Blank Map is Ctrl+N, New Map from Lane… is Ctrl+Shift+N, Open (projects or lane files) is Ctrl+O. Check
  `window.py` for clashes before adding a shortcut.
- App preferences go in QSettings (texture folders: `textures/folders`). Anything belonging to a level goes in the project.
- The user's picture folder is `~/Games/Hyperbowl/Textures`.
- This editor is for ordinary players: use plain words in the UI, not format jargon.

## Tests
`test_hbeditor`, `test_autosave`, `test_settings`, `test_texture_picker`, `test_prefabs`, `test_model_import`,
`test_ball_skin`, `test_viewport_qol`, `test_game_environment`. `tools/editor_shot.py` screenshots the real window.
