"""Shared test setup: import paths, and default HB_DATA to the local disc copy when it exists."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
for sub in ("tools", "editor"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

_DISC = Path.home() / "Games/Hyperbowl/disc/HyperSrc/Data"
if "HB_DATA" not in os.environ and (_DISC / "level1.dat").is_file():
    os.environ["HB_DATA"] = str(_DISC)
