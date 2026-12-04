"""Find the pre-editor version of a game Data file.

Install & Play overwrites files in the game's Data folder (after backing them up). If a stage is later
opened from that same folder, the editor must build from the *original* files, not from its own
previous output, or edits would be applied twice (a duplicate would become "original" geometry).

The original is the copy in the earliest backup that is still active (not restored) for that Data
folder: the state before the first editor install that hasn't been undone.
"""
import json
from pathlib import Path

BACKUP_ROOTS: list[Path] = []  # registered by the app (views/workflow.py) and by tests


def register(root: Path) -> None:
    root = Path(root)
    if root not in BACKUP_ROOTS:
        BACKUP_ROOTS.append(root)


def original(directory: Path, name: str) -> Path | None:
    """Backed-up original of `name` in `directory`, or None when the editor hasn't replaced it."""
    data_dir = str(Path(directory).resolve())
    found = []
    for root in BACKUP_ROOTS:
        for manifest_path in Path(root).glob("*/manifest.json"):
            try:
                manifest = json.loads(manifest_path.read_text())
            except (OSError, ValueError):
                continue
            if manifest.get("data_dir") != data_dir or manifest.get("restored"):
                continue
            files = {key.casefold(): (key, exists) for key, exists in manifest.get("files", {}).items()}
            entry = files.get(name.casefold())
            if entry and entry[1]:
                candidate = manifest_path.parent / "originals" / entry[0]
                if candidate.is_file():
                    found.append((manifest_path.parent.name, candidate))
    return min(found)[1] if found else None  # backup folder names start with a UTC timestamp
