# Guide: in-game testing, installer and AppImage

Git rules and setup: root `AGENTS.md`, `HANDOFF.md`. Paths are dumbgoy88's machine.

## Testing in the real game
1. **Check the user isn't playing:** `ps -eo comm | grep -E "^(gamescope|wine)"` (`pgrep` matches its own command line).
2. Export and install through the editor code (`NativeBackend.export`, `io.install.install_files`), which makes a backup.
   Installed data: `~/Games/Hyperbowl/prefix/drive_c/Hyper Entertainment/HyperBowl Arcade Edition/Data/`.
3. If the test assumes the normal ball start, also install the **original** `<lane>_start.gaf`. The user's own may be
   installed and would move the ball and camera.
4. Run `python tools/gametest.py launch` as a long-lived background job. If its shell dies, the game dies.
5. Press Return to wake the menu, then Return for lane, players and name. Use `gametest.py key Return`, `roll 50 -30`
   and `shot x.png`. Capture a burst (every 0.35 s) after a roll; single shots are easy to mistime.
6. `gametest.py kill`, then `io.install.restore_files` with **only the backup this test made**. Compare checksums with
   the state before the test. The user's own level must come back exactly.
7. Log the result as the next numbered test in `docs/progress/ingame.md` (grep it for earlier results).

Give test objects a colour that contrasts with the lane. Only `play-hyperbowl.sh` launches the game; the desktop
`HyperBowl.exe` is a stub. Launch the editor in its own scope (`systemd-run --user --scope ... ./run-editor.sh`) if it
should outlive the agent session.

## Installer and launchers
- `install.sh` downloads the disc image and the DRM-free exe (SHA-256 pinned) to `~/Games/Hyperbowl`, then sets up the
  Wine prefix (`tools/linux/play-hyperbowl.sh --install-only`), menu entries and venv (`run-editor.sh --setup-only`).
- `run-editor.sh` creates `.venv` and exports `HB_GAME_ROOT`, which `views/workflow.py` reads. `HB_WINDOWED=1` runs
  the game in a window. `tools/linux/game-root.sh` is the shared game-folder lookup.
- Test installer changes in a throwaway folder, not the real install.

## AppImage and releases
- Build with `./tools/linux/build-appimage.sh` (x86-64). Python, packager and runtime versions are pinned in the script;
  wheels in `tools/linux/appimage-wheels.lock`.
- When adding a Qt module or plugin, update the script's allowlists and check both X11 and Wayland.
- Pushing a `v*` tag runs `.github/workflows/appimage.yml` and **publishes a release**, so only do it when asked. A
  manual run only uploads an artifact. Verification log: `docs/progress/appimage.md`.

## Tests
`test_game_environment`, the install/restore tests in `test_hbeditor`, and `test_native_editing`.
