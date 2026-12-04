"""Drive the real game for in-game verification (no desktop interaction needed).

The game is started with the user's own launcher (`~/Games/Hyperbowl/play-hyperbowl.sh`),
which runs it inside gamescope. Gamescope starts a private Xwayland (e.g. `:2`). Screenshots
and keys go to that X server: GetImage for pixels, XTEST for keys.

IMPORTANT: run `launch` as a long-lived background process (e.g. a background shell job that is
not killed when your command returns). If the launching shell dies, gamescope's reaper kills the game.

    python tools/gametest.py launch [log]   # blocks while the game runs; logs to research/game.log
    python tools/gametest.py display        # print the gamescope X display (parsed from the log)
    python tools/gametest.py shot out.png   # screenshot the game window (800x600)
    python tools/gametest.py key Return [n] # tap a key n times (X keysym names: Return, Escape, Left...)
    python tools/gametest.py kill           # stop the game (wineserver -k)

Verified 2026-12-03: lane select -> Return (lane) -> Return (1 player) -> the stage loads.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from PIL import Image
from Xlib import X, XK, display
from Xlib.ext import xtest

GAME_ROOT = Path.home() / "Games/Hyperbowl"
PREFIX = GAME_ROOT / "prefix"
LAUNCHER = GAME_ROOT / "play-hyperbowl.sh"
REPO = Path(__file__).resolve().parents[1]
LOG = Path(os.environ.get("HB_GAME_LOG", REPO / "research/game.log"))
TITLE = "Hyperbowl"


def game_display():
    if os.environ.get("HB_DISPLAY"):
        return os.environ["HB_DISPLAY"]
    hits = re.findall(r"Starting Xwayland on (:\d+)", LOG.read_text(errors="ignore")) if LOG.exists() else []
    if not hits:
        sys.exit(f"no gamescope display found in {LOG}; is the game running?")
    return hits[-1]


def find_window(win, title=TITLE):
    try:
        if (win.get_wm_name() or "") == title:
            return win
        for child in win.query_tree().children:
            hit = find_window(child, title)
            if hit:
                return hit
    except Exception:
        pass
    return None


def launch():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "w") as log:
        return subprocess.call([str(LAUNCHER)], cwd=GAME_ROOT, stdout=log, stderr=log)


def shot(out):
    d = display.Display(game_display())
    win = find_window(d.screen().root) or d.screen().root
    g = win.get_geometry()
    raw = win.get_image(0, 0, g.width, g.height, X.ZPixmap, 0xFFFFFFFF)
    Image.frombytes("RGB", (g.width, g.height), raw.data, "raw", "BGRX").save(out)
    print(out)


def key(name, times=1, hold=0.08):
    d = display.Display(game_display())
    code = d.keysym_to_keycode(XK.string_to_keysym(name))
    if not code:
        sys.exit(f"unknown key {name}")
    for _ in range(times):
        xtest.fake_input(d, X.KeyPress, code); d.sync(); time.sleep(hold)
        xtest.fake_input(d, X.KeyRelease, code); d.sync(); time.sleep(0.25)


def roll(steps=40, dy=-25, dx=0, delay=0.02):
    """Push the ball: relative mouse motion (negative dy = away from the player = forward)."""
    d = display.Display(game_display())
    for _ in range(steps):
        xtest.fake_input(d, X.MotionNotify, detail=True, x=dx, y=dy)
        d.sync()
        time.sleep(delay)


def kill():
    subprocess.run(["wineserver", "-k"], env=dict(os.environ, WINEPREFIX=str(PREFIX)))


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or ["help"]
    if cmd == "launch":
        sys.exit(launch())
    elif cmd == "display":
        print(game_display())
    elif cmd == "shot":
        shot(args[0] if args else "game.png")
    elif cmd == "key":
        key(args[0], int(args[1]) if len(args) > 1 else 1)
    elif cmd == "roll":
        roll(*(int(a) for a in args))
    elif cmd == "kill":
        kill()
    else:
        print(__doc__)
