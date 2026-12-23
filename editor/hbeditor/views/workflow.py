"""File dialogs, preferences, and explicit game installation actions."""
from dataclasses import replace as dataclass_replace
import os
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QUndoCommand
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
    QLineEdit, QMessageBox, QPushButton, QWidget,
)

from hbtools.exe_patch import PatchError, original_of, patch_version, set_patch

from ..io.install import active_backups, install_files, restore_files, targets
from ..io.project import atomic_write, load_project, save_project
from ..model.backend import BACKENDS, Project, STAGE_FILE_NAMES
from ..model.demo import template

# install.sh records the game folder; run-editor.sh exports it as HB_GAME_ROOT.
GAME_ROOT = Path(os.environ.get("HB_GAME_ROOT") or Path.home() / "Games" / "Hyperbowl").expanduser()
GAME_DATA = GAME_ROOT / "prefix/drive_c/Hyper Entertainment/HyperBowl Arcade Edition/Data"
LAUNCHER = GAME_ROOT / "play-hyperbowl.sh"
BUTTON = QMessageBox.StandardButton


# What a blank map keeps of Classic (regalley_castle_v1v1): ball, pins, the lane (deck, pin deck, guards,
# backstop, gutters, foul line) and the two lights. Everything else is scenery.
BLANK_KEEP = tuple(f"regalley_castle_v1v1/{i}" for i in (0, 1, 2, 4, 6))

# levelN.dat (N = the scene the script declares) -> the lane's script number (v5-…sceneM.enc).
DAT_TO_SCRIPT = {1: 1, 2: 2, 3: 4, 4: 5, 5: 3, 6: 6}


def game_environment() -> dict[str, str] | None:
    """Let Wine use the host libraries and plugins when launched from an AppImage."""
    if not (os.environ.get("APPIMAGE") or os.environ.get("APPDIR")):
        return None
    bundle_vars = {"APPIMAGE", "APPDIR", "ARGV0", "OWD", "LD_LIBRARY_PATH", "LD_PRELOAD",
                   "PYTHONHOME", "PYTHONPATH", "QML2_IMPORT_PATH", "QML_IMPORT_PATH"}
    return {key: value for key, value in os.environ.items()
            if key not in bundle_vars and not key.startswith("QT_")}


def editor_running(pid) -> bool:
    """Whether another running editor has this process id (ids are reused, e.g. after a restart)."""
    if type(pid) is not int or pid <= 0 or pid == os.getpid():
        return False
    try:
        return b"hbeditor" in Path(f"/proc/{pid}/cmdline").read_bytes().lower()
    except OSError:
        return False


def readable_time(stamp: str) -> str:
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%d %B %Y, %H:%M")
    except ValueError:
        return "an unknown time"


def lane_index(name: str) -> int | None:
    """Lane number for a game file name: v5-…sceneM.enc -> M, levelN.dat -> its script's M."""
    import re
    name = name.lower()
    if match := re.fullmatch(r"v5-[a-z]+scene([1-6])\.enc", name):
        return int(match[1])
    if match := re.fullmatch(r"level([1-6])\.dat", name):
        return DAT_TO_SCRIPT[int(match[1])]
    return None


class Workflow(QObject):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self.settings = QSettings()
        self.path: Path | None = None
        self.backups  # registers the backup folder for pristine-source lookups (model/pristine.py)
        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(90_000)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start()

    @property
    def autosave_dir(self) -> Path:
        root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
        return root / "hyperbowl-editor"

    # Each running editor has its own autosave, so two open editors can't overwrite or clear each other's.
    @property
    def autosave_path(self) -> Path:
        return self.autosave_dir / f"autosave-{os.getpid()}.hbproj"

    @property
    def autosave_info_path(self) -> Path:
        return self.autosave_path.with_suffix(".json")

    def clear_autosave(self) -> None:
        self.autosave_path.unlink(missing_ok=True)
        self.autosave_info_path.unlink(missing_ok=True)

    def autosave(self) -> None:
        if self.window.document.undo.isClean():
            return
        try:
            self.autosave_dir.mkdir(parents=True, exist_ok=True)
            save_project(self.autosave_path, self.window.document.project, self.window.editor_state())
            metadata = json.dumps({
                "source": str(self.path) if self.path else None,
                "time": datetime.now(timezone.utc).isoformat(), "pid": os.getpid(),
            }).encode("utf-8")
            atomic_write(self.autosave_info_path, metadata)
        except (OSError, ValueError) as error:
            self.window.note(f"Autosave failed, so save your project yourself: {error}")

    def recovery_prompt(self, when: str) -> bool:
        return QMessageBox.question(
            self.window, "Recover autosave",
            f"HyperBowl Editor didn't close properly. Recover unsaved work from {when}?",
            BUTTON.Yes | BUTTON.No, BUTTON.Yes,
        ) == BUTTON.Yes

    def recover_autosave(self) -> bool:
        """Offer the work of editors that crashed, newest first. True once one is open again."""
        found = []
        for info_path in self.autosave_dir.glob("autosave*.json"):  # "autosave.json": written by v0.2.0 and older
            saved = info_path.with_suffix(".hbproj")
            try:
                info = json.loads(info_path.read_text(encoding="utf-8"))
                if saved.is_file() and not editor_running(info.get("pid")):
                    found.append((str(info.get("time", "")), info, saved, info_path))
            except (OSError, ValueError, AttributeError):
                continue
        for when, info, saved, info_path in sorted(found, key=lambda entry: entry[0], reverse=True):
            if not self.recovery_prompt(readable_time(when)):
                saved.unlink(missing_ok=True)
                info_path.unlink(missing_ok=True)
                continue
            try:
                project, state = load_project(saved)
                source = Path(info["source"]) if info.get("source") else None
                self.replace(self.with_game_files(project), source, state)
            except Exception as error:  # noqa: BLE001 - the file stays for another try
                self.fail(error, f"Couldn't recover the autosave. It's still at {saved}")
                continue
            self.window.document.undo.push(QUndoCommand("Recovered autosave"))
            self.autosave()  # safe again before the old copy goes
            if saved != self.autosave_path and self.autosave_path.is_file():
                saved.unlink(missing_ok=True)
                info_path.unlink(missing_ok=True)
            return True
        return False

    @property
    def target(self) -> Path:
        return Path(self.settings.value("game/data", str(GAME_DATA), type=str)).expanduser()

    @property
    def launcher(self) -> Path:
        return Path(self.settings.value("game/launcher", str(LAUNCHER), type=str)).expanduser()

    @property
    def backups(self) -> Path:
        storage = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        root = Path(storage) / "backups"
        from ..model.pristine import register
        register(root)  # stages opened from the game folder read originals, not our own installs
        return root

    def confirm_discard(self) -> bool:
        if self.window.document.undo.isClean():
            return True
        result = QMessageBox.warning(self.window, "Unsaved changes", "Save changes to this project?",
                                     BUTTON.Save | BUTTON.Discard | BUTTON.Cancel, BUTTON.Save)
        return result == BUTTON.Discard or (result == BUTTON.Save and self.save())

    def replace(self, project: Project, path: Path | None = None, state: dict | None = None) -> None:
        self.window.document.open(project)  # raises before anything changes if it can't
        self.clear_autosave()
        self.path = path
        if state:
            self.window.restore_editor_state(state)
        elif project.backend == "native":
            self.window.viewport.gl.view_start()
        self.window.refresh_title()

    def new(self) -> None:
        if self.confirm_discard():
            self.replace(Project(template(), "demo"))
            self.window.note("Created a stage from the Bowling Lane template.")

    def open_project(self) -> None:
        start = str(self.project_folder())
        filename, _ = QFileDialog.getOpenFileName(
            self.window, "Open a project or a game lane", start,
            "Projects and game lanes (*.hbproj *.enc *.dat);;HyperBowl projects (*.hbproj);;"
            "Game lanes (v5-*scene*.enc level*.dat)")
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() == ".hbproj":
            self.open_path(path)
        elif (index := lane_index(path.name)) is not None:
            if self.confirm_discard():
                self.open_lane(path.parent, index)
        else:
            self.fail(ValueError(f"{path.name} isn't a lane. Pick a v5-…sceneN.enc or levelN.dat file "
                                 "(common.dat and v5-commonscenes.enc are shared by every lane)."))

    def project_folder(self) -> Path:
        """Where the last project was saved or opened, else Documents."""
        last = Path(self.settings.value("project/folder", "", type=str) or "/nonexistent")
        if last.is_dir():
            return last
        documents = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
        return documents if documents.is_dir() else Path.home()

    def with_game_files(self, project: Project) -> Project:
        """A project made on another computer points at that computer's game folder: use this one's instead."""
        if project.backend != "native" or (project.data_dir is not None and project.data_dir.is_dir()):
            return project
        folder = self.stage_folder()
        if folder is None:
            self.window.note("This project's game files weren't found. Set the game's Data folder in "
                             "File > Preferences, then open it again.")
            return project
        return dataclass_replace(project, data_dir=folder)

    def open_path(self, path: Path) -> None:
        if not path.is_file():
            self.settings.setValue("project/recent", [p for p in self.recent() if p != str(path)])
            self.fail(FileNotFoundError(f"{path} isn't there any more."))
            return
        if not self.confirm_discard():
            return
        try:
            project, state = load_project(path)
            self.replace(self.with_game_files(project), path, state)
            self.remember(path)
            self.window.note(f"Opened {path.name}.")
        except Exception as error:  # noqa: BLE001 - a damaged project must not fail silently
            self.fail(error, f"Couldn't open {path.name}")

    def new_blank(self, ask: bool = True) -> bool:
        """A bare Classic lane: lane, gutters, pins and ball stay; every piece of scenery is removed.

        Removed scenery keeps its names (the lane script still animates them), so the map installs and plays like
        any edited lane; Edit > Restore All Removed Geometry brings the scenery back."""
        folder = self.stage_folder()
        if folder is None:
            self.window.note("The game's Data folder wasn't found; set it in File > Preferences to make a blank map.")
            return False
        if ask and not self.confirm_discard():
            return False
        try:
            self.replace(BACKENDS["native"].open_stage(folder, 1))
        except (OSError, ValueError) as error:
            self.fail(error)
            return False
        document = self.window.document
        keys = [key for key, item in document.node_items().items()
                if not any(item.path == keep or item.path.startswith(keep + "/") for keep in BLANK_KEEP)]
        document.remove_geometry(keys)
        document.undo.clear()
        document.undo.setClean()
        self.window.viewport.gl.view_start()
        self.window.refresh_title()
        self.window.note("New blank map (Classic lane, scenery removed). Add shapes from Add, props from Prefabs.")
        return True

    def stage_folder(self) -> Path | None:
        """The game's Data folder when it holds the lane files (the editor reads backed-up originals there)."""
        from ..model.native_scene import find_file
        folder = self.target
        try:
            return folder if find_file(folder, "level1.dat") and find_file(folder, "common.dat") else None
        except (OSError, ValueError):
            return None

    def open_stage(self) -> None:
        """Start a map from one of the game's six lanes (no folder dialog when the game is installed)."""
        # In-game lane names, in the order of the shipped script files (STAGE_FILE_NAMES).
        lanes = ("Classic", "Pins of Rome", "Yosemite", "High Seas", "San Francisco 2099", "Tokyo")
        stages = [f"{lane}   ({name})" for lane, name in zip(lanes, STAGE_FILE_NAMES)]
        other = "Other Data folder…"
        folder = self.stage_folder()
        choice = None
        if folder is not None:
            choice, ok = QInputDialog.getItem(
                self.window, "New map from a lane",
                "Start from which lane? The game's files stay untouched until you Install.",
                [*stages, other], 0, False)
            if not ok:
                return
        if choice is None or choice == other:
            picked = QFileDialog.getExistingDirectory(
                self.window, "Select the HyperBowl Data folder (the one with level1.dat)", str(self.target))
            if not picked:
                return
            folder = Path(picked)
            choice, ok = QInputDialog.getItem(self.window, "New map from a lane", "Start from which lane?",
                                              stages, 0, False)
            if not ok:
                return
        if self.confirm_discard():
            self.open_lane(folder, stages.index(choice) + 1)

    def open_lane(self, folder: Path, index: int) -> None:
        """Open lane `index` (1-6, the number in its v5-…sceneN.enc script) from a Data folder."""
        try:
            project = BACKENDS["native"].open_stage(folder, index)
            self.replace(project)
            from ..model.pristine import original
            note = f"Opened {project.script_name}. Use Save Project to keep an editable copy."
            if original(folder, project.script_name) or original(
                    folder, f"level{project.stage.scene_index}.dat"):
                note += " This folder holds an installed edit; the editor reads the backed-up originals."
            self.window.note(note)
        except (OSError, ValueError) as error:
            self.fail(error)

    def save(self, choose: bool = False) -> bool:
        path = self.path
        if path is None or choose:
            filename, _ = QFileDialog.getSaveFileName(self.window, "Save HyperBowl project",
                                                      str(path or self.project_folder() / "My lane.hbproj"),
                                                       "HyperBowl projects (*.hbproj)")
            if not filename:
                return False
            path = Path(filename)
            if path.suffix.lower() != ".hbproj":
                path = path.with_name(path.name + ".hbproj")
        try:
            save_project(path, self.window.document.project, self.window.editor_state())
        except (OSError, ValueError) as error:
            self.fail(error)
            return False
        self.path = path.resolve()
        self.window.document.undo.setClean()
        self.clear_autosave()
        self.remember(self.path)
        self.window.refresh_title()
        self.window.note(f"Saved {path.name}.")
        return True

    def normal_close(self) -> None:
        self.clear_autosave()

    def recent(self) -> list[str]:
        return self.settings.value("project/recent", [], type=list)

    def remember(self, path: Path) -> None:
        full = str(path.resolve())
        self.settings.setValue("project/folder", str(path.resolve().parent))
        self.settings.setValue("project/recent", [full, *(p for p in self.recent() if p != full)][:10])

    def outputs(self) -> dict[str, bytes]:
        if any(issue.severity == "error" for issue in self.window.validate()):
            raise ValueError("Resolve errors in the Problems panel before exporting.")
        document = self.window.document
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)  # large lanes take a few seconds
        try:
            return document.backend.export(document.project)
        finally:
            QApplication.restoreOverrideCursor()

    def export(self) -> None:
        folder = QFileDialog.getExistingDirectory(self.window, "Export stage files")
        if not folder:
            return
        try:
            files = self.outputs()
            paths = targets(Path(folder), files)
            source = self.window.document.project.data_dir
            protected = {self.target.resolve()}
            if source is not None:
                protected.add(source.resolve())
            if Path(folder).resolve() in protected:
                raise ValueError("Use Install & Play to publish to the configured game Data folder.")
            if any(path.exists() for path in paths.values()) and QMessageBox.question(
                self.window, "Replace exported files?", "Replace matching files in this export folder?",
                BUTTON.Yes | BUTTON.Cancel, BUTTON.Cancel,
            ) != BUTTON.Yes:
                return
            for name, path in paths.items():
                atomic_write(path, files[name])
            self.window.note(f"Exported {', '.join(files)}.")
        except Exception as error:  # noqa: BLE001 - building a level can fail in many ways; never silently
            self.fail(error, "Couldn't export the lane")

    def install(self) -> None:
        try:
            document = self.window.document
            if document.project.backend == "demo":
                raise ValueError("Open an original game stage to install it. The Bowling Lane template is an editor demo.")
            files = self.outputs()
            data_dir, launcher = self.target.resolve(), self.launcher.resolve()
            targets(data_dir, files)
            if not launcher.is_file():
                raise FileNotFoundError(f"Launcher not found: {launcher}")
            answer = QMessageBox.question(
                self.window, "Install & Play",
                "Put this lane in the game and start it?\n\nThe game's current files are backed up first; "
                "Game > Restore Originals puts them back.\n\nFiles: " + ", ".join(files) + f"\nFolder: {data_dir}",
                BUTTON.Yes | BUTTON.Cancel, BUTTON.Yes,
            )
            if answer != BUTTON.Yes:
                return
            backup = install_files(data_dir, files, self.backups)
            self.window.note(f"Installed stage. Backup saved to {backup}")
            subprocess.Popen(["bash", str(launcher)], cwd=launcher.parent, start_new_session=True,
                             env=game_environment())
        except Exception as error:  # noqa: BLE001 - building a level can fail in many ways; never silently
            self.fail(error, "Couldn't install the lane")

    def restore(self) -> None:
        try:
            data_dir = self.target
            backups = active_backups(data_dir, self.backups)
            if not backups:
                raise ValueError("Nothing to restore: the editor hasn't changed the game's files.")
            box = QMessageBox(QMessageBox.Icon.Question, "Restore Originals",
                              "Put the game's own files back?", parent=self.window)
            box.setInformativeText(f"You have installed {len(backups)} time{'s' * (len(backups) != 1)} since the "
                                   f"originals.\nFolder: {data_dir}\n\nYour projects are not affected.")
            everything = box.addButton("Restore Originals", QMessageBox.ButtonRole.AcceptRole)
            last = box.addButton("Undo Last Install Only", QMessageBox.ButtonRole.AcceptRole) if len(
                backups) > 1 else None
            box.addButton(BUTTON.Cancel)
            box.setDefaultButton(everything)
            box.exec()
            if box.clickedButton() is everything:
                self.restore_all()
            elif last is not None and box.clickedButton() is last:
                restore_files(data_dir, backups[0])
                self.window.note("Undid the last install.")
        except (OSError, ValueError) as error:
            self.fail(error)

    def restore_all(self) -> None:
        """Undo every install, newest first, which ends at the files the game came with."""
        for backup in active_backups(self.target, self.backups):
            restore_files(self.target, backup)
        self.window.note("The game's original files are back.")

    @property
    def game_exe(self) -> Path:
        return self.target.parent / "Hyperbowl_unpacked.exe"

    EXE_PATCHES = {
        "seamless_camera": (
            "Seamless camera turning",
            "Patch the game so a camera that turns with the ball keeps turning smoothly past straight backwards, "
            "instead of swinging back the long way?\n\nStages whose camera faces down the lane are not affected.",
            "Seamless camera turning is on.", "Seamless camera turning is off."),
        "xinput": (
            "Controller support",
            "Patch the game so the left stick of an Xbox-style (XInput) controller rolls the ball, like the "
            "trackball or mouse?\n\nThe mouse keeps working, and without a controller nothing changes.",
            "Controller support is on: the left stick rolls the ball.", "Controller support is off."),
    }

    def exe_patch(self, name: str) -> bool | None:
        """Whether the game exe has a patch (None: no exe, or not the version the patches know)."""
        version = self.exe_patch_version(name)
        return None if version is None else version > 0

    def exe_patch_version(self, name: str) -> int | None:
        """0 off, 1 current, 2… an older version (see hbtools.exe_patch.patch_version), None unknown."""
        try:
            data = self.game_exe.read_bytes()
            return patch_version(data, name) if original_of(data) is not None else None
        except (OSError, ValueError):
            return None

    def set_exe_patch(self, name: str, on: bool) -> None:
        title, question, done_on, done_off = self.EXE_PATCHES[name]
        try:
            exe = self.game_exe
            data = exe.read_bytes()
            original = original_of(data)
            if original is None:
                raise PatchError(f"{exe.name} isn't the game version the patches were made for.")
            if on and patch_version(data, name) not in (0, 1):
                question = f"The game has an older version of this patch. Update it?\n\n{question}"
            if on and QMessageBox.question(
                self.window, title,
                f"{question}\n\nThis changes {exe} (a copy of the original is kept in the backups folder). "
                "Players of your stage need the same patch.",
                BUTTON.Yes | BUTTON.Cancel, BUTTON.Cancel,
            ) != BUTTON.Yes:
                return
            if on:
                self.backups.mkdir(parents=True, exist_ok=True)
                copy = self.backups / f"{exe.stem}.original{exe.suffix}"
                if not copy.exists():
                    atomic_write(copy, original)
            updated = on and patch_version(data, name) not in (0, 1)
            atomic_write(exe, set_patch(data, name, on))
            self.window.note(f"{title} is updated." if updated else done_on if on else done_off)
        except (OSError, ValueError) as error:
            self.fail(error)

    def seamless_camera(self) -> bool | None:
        return self.exe_patch("seamless_camera")

    def set_seamless_camera(self, on: bool) -> None:
        self.set_exe_patch("seamless_camera", on)

    def preferences(self) -> None:
        window = QDialog(self.window)
        window.setWindowTitle("Preferences")
        window.resize(660, 155)
        form = QFormLayout(window)

        def browse(label: str, value: Path, directory: bool) -> QLineEdit:
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            field = QLineEdit(str(value))
            button = QPushButton("Browse…")
            layout.addWidget(field)
            layout.addWidget(button)
            form.addRow(label, row)

            def choose() -> None:
                path = (QFileDialog.getExistingDirectory(window, label, field.text()) if directory
                        else QFileDialog.getOpenFileName(window, label, field.text())[0])
                if path:
                    field.setText(path)

            button.clicked.connect(choose)
            return field

        target = browse("Game Data folder", self.target, True)
        launcher = browse("Game launcher", self.launcher, False)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        buttons.accepted.connect(window.accept)
        buttons.rejected.connect(window.reject)
        if window.exec() and target.text().strip() and launcher.text().strip():
            self.settings.setValue("game/data", target.text().strip())
            self.settings.setValue("game/launcher", launcher.text().strip())
            self.window.note("Updated game paths." if self.stage_folder() is not None else
                             "Saved, but that Data folder has no lanes in it (level1.dat and common.dat).")

    def fail(self, error: Exception, what: str = "") -> None:
        detail = str(error.args[0]) if isinstance(error, KeyError) and error.args else str(error)
        message = f"{what}: {detail or type(error).__name__}" if what else detail
        self.window.note(message)
        QMessageBox.warning(self.window, "HyperBowl Level Editor", message)
