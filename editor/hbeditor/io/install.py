"""Backup-first publication of a backend's flat game Data file set."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import shutil
import stat
from typing import Iterator
from uuid import uuid4

from .project import atomic_write


def targets(data_dir: Path, names) -> dict[str, Path]:
    if not data_dir.is_dir():
        raise ValueError(f"Data folder does not exist: {data_dir}")
    paths = {}
    seen = set()
    existing = {entry.name.casefold(): entry for entry in data_dir.iterdir()}
    for name in names:
        if (not isinstance(name, str) or name in ("", ".", "..") or Path(name).name != name
                or "\\" in name or name.casefold() in seen):
            raise ValueError(f"Invalid export filename: {name!r}")
        seen.add(name.casefold())
        path = existing.get(name.casefold(), data_dir / name)
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Expected a regular Data file: {path}")
        paths[name] = path
    return paths


@contextmanager
def locked(data_dir: Path, backup_root: Path) -> Iterator[None]:
    backup_root.mkdir(parents=True, exist_ok=True)
    if backup_root.resolve().is_relative_to(data_dir.resolve()):
        raise ValueError("Select a backup folder outside the game Data folder")
    with (backup_root / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def install_files(data_dir: Path, files: dict[str, bytes], backup_root: Path) -> Path:
    if not files:
        raise ValueError("The backend produced no installable files")
    data_dir = data_dir.resolve()
    if backup_root.resolve().is_relative_to(data_dir):
        raise ValueError("Select a backup folder outside the game Data folder")
    with locked(data_dir, backup_root):
        paths = targets(data_dir, files)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        backup = backup_root / f"{stamp}-{uuid4().hex[:8]}"
        backup.mkdir()
        originals = backup / "originals"
        originals.mkdir()
        entries = {}
        for name, path in paths.items():
            exists = path.exists()
            entries[path.name] = exists
            if exists:
                shutil.copy2(path, originals / path.name)
        manifest = {"data_dir": str(data_dir), "files": entries}
        atomic_write(backup / "manifest.json", json.dumps(manifest).encode())
        changed = {}
        try:
            for name, path in paths.items():
                mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
                atomic_write(path, files[name], mode)
                changed[path.name] = path
        except OSError:
            restore_entries(originals, entries, changed)
            manifest["restored"] = True
            atomic_write(backup / "manifest.json", json.dumps(manifest).encode())
            raise
        return backup


def restore_entries(originals: Path, entries: dict[str, bool], paths: dict[str, Path]) -> None:
    contents = {}
    for name in paths:
        if entries[name]:
            original = originals / name
            contents[name] = original.read_bytes(), stat.S_IMODE(original.stat().st_mode)
    for name, path in paths.items():
        if name in contents:
            atomic_write(path, *contents[name])
        else:
            path.unlink(missing_ok=True)


def restore_files(data_dir: Path, backup: Path) -> None:
    data_dir = data_dir.resolve()
    with locked(data_dir, backup.parent):
        manifest_path = backup / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        if manifest["data_dir"] != str(data_dir) or manifest.get("restored"):
            raise ValueError("This backup is unavailable for the selected Data folder")
        entries = manifest["files"]
        restore_entries(backup / "originals", entries, targets(data_dir, entries))
        manifest["restored"] = True
        atomic_write(manifest_path, json.dumps(manifest).encode())


def active_backups(data_dir: Path, backup_root: Path) -> list[Path]:
    """Backups of installs into `data_dir` that haven't been undone, newest first."""
    found = []
    for path in sorted(backup_root.glob("*/manifest.json"), reverse=True):
        manifest = json.loads(path.read_text())
        if manifest["data_dir"] == str(data_dir.resolve()) and not manifest.get("restored"):
            found.append(path.parent)
    return found


def latest_backup(data_dir: Path, backup_root: Path) -> Path | None:
    return next(iter(active_backups(data_dir, backup_root)), None)
