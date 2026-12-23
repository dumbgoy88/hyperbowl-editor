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
| `theme.py`, `icons.py`, `help.py` | Colours and widget styles; toolbar icons drawn in code; Help texts and shortcut list |

## Rules
- Views hold no level data. They call `Document` methods and refresh from its signals (`changed`, `reset`,
  `textures_changed`, `selection_changed`).
- **Never delete a widget while it is handling its own event.** Pressing Enter in a number box rebuilds the panel, so
  swap panels with `Inspector.replace_panel` (`deleteLater`) and defer list/tree rebuilds. This caused real crashes.
- Property names, types and labels come from `model/schema.py`. Don't hard-code them in widgets.
- Settings marked `*` in Stage Settings are inferred, not confirmed in-game.
- New Blank Map is Ctrl+N, New Map from Lane… is Ctrl+Shift+N, Open (projects or lane files) is Ctrl+O. Install & Play is F5. Check
  `window.py` for clashes before adding a shortcut, and list it in `help.py`.
- Shortcuts on letters go in `GLViewport.keyPressEvent`, after the flying keys: a `QShortcut` on W or E would stop flying.
- Hints and warnings: `setObjectName("hint")` / `("warning")`, not inline colours. Hold a Python reference to widgets
  given to `setCornerWidget`, or they vanish.
- Never let a file or export error pass silently: catch it and call `Workflow.fail`. Level building raises `KeyError` too.
- Each running editor autosaves to its own `autosave-<pid>.hbproj` in `~/.local/state/hyperbowl-editor`.
- App preferences go in QSettings (texture folders: `textures/folders`). Anything belonging to a level goes in the project.
- The user's picture folder is `~/Games/Hyperbowl/Textures`.
- This editor is for ordinary players: use plain words in the UI, not format jargon.

## Tests
`test_hbeditor`, `test_autosave`, `test_settings`, `test_texture_picker`, `test_prefabs`, `test_model_import`,
`test_ball_skin`, `test_viewport_qol`, `test_game_environment`, `test_usability_sweep`. `tools/editor_shot.py`
screenshots the real window; run it through `tools/offscreen.sh` so it can't take the keyboard from someone working.
