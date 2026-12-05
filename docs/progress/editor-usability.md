# Editor usability (2026-12-04)

- Fly-mode mouse look now follows the usual direction: moving the mouse up looks up.
- Menu and prefab drops offer to open a game stage when the demo template is open.
- **New Map from Lane…** uses the installed game folder from `HB_GAME_ROOT`; it no longer asks for a folder. **Open** accepts projects and lane files: `levelN.dat` maps to its scene script through `DAT_TO_SCRIPT`, and `v5-*sceneN.enc` opens directly.
- **New Blank Map** (Ctrl+N) starts with a blank Classic lane. `BLANK_KEEP` preserves the ball, pins, lane group, and lights; `reg_comit` remains because it is a script entity. **New Map from Lane…** is Ctrl+Shift+N; **Open** is Ctrl+O.
- Ctrl+C / Ctrl+V copy and paste objects at the mouse as one undo macro. Mouse scaling supports multiplicative axis handles and a uniform centre handle. Press **S** in the 3D view for modal scaling; X/Y/Z lock an axis, Enter or click applies, Esc or right-click cancels, and Shift snaps by 0.1.
- Enter in a Properties or Settings number box no longer crashes while rebuilding the panel; the replaced panel is deleted later.
- The backstop can be reached by selecting the lane (`lain`) → Properties → **Expand into parts** → `back_stop`. It is untested in-game whether the ball still stops without it.
