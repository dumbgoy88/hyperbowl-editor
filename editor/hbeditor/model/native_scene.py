"""Optional hbtools.scene integration for lossless native script IO and validation."""
from functools import lru_cache
from pathlib import Path
from types import ModuleType

from .stage import Diagnostic

XOR = bytes(value ^ 255 for value in range(256))


def scene_module() -> ModuleType | None:
    try:
        import hbtools.scene as scene
    except ModuleNotFoundError as error:
        if error.name not in ("hbtools", "hbtools.scene"):
            raise
        return None
    return scene


def decode(data: bytes) -> str:
    scene = scene_module()
    return (scene.decode(data) if scene else data.translate(XOR)).decode("latin-1")


def encode(text: str) -> bytes:
    data = text.encode("latin-1")
    scene = scene_module()
    return scene.encode(scene.serialize(scene.parse(data))) if scene else data.translate(XOR)


def find_file(directory: Path, name: str) -> Path | None:
    """The file to *read* for `name`: the pre-editor original when Install & Play replaced it."""
    live = next((path for path in directory.iterdir() if path.name.casefold() == name.casefold()), None)
    if live is None:
        return None
    from .pristine import original
    backed_up = original(directory, live.name)
    return backed_up if backed_up is not None else live


@lru_cache(maxsize=6)
def common_script(path: Path, mtime_ns: int, size: int):
    scene = scene_module()
    return scene.read(path) if scene else None


def validate(text: str, directory: Path | None) -> tuple[Diagnostic, ...] | None:
    scene = scene_module()
    if scene is None:
        return None
    try:
        parsed = scene.parse(text.encode("latin-1"))
    except UnicodeEncodeError as error:
        line = text.count("\n", 0, error.start) + 1
        return (Diagnostic(line, "Native stage scripts use Latin-1. Replace the unsupported character."),)
    common = None
    if directory is not None and directory.is_dir():
        if path := find_file(directory, "v5-commonscenes.enc"):
            info = path.stat()
            common = common_script(path, info.st_mtime_ns, info.st_size)
    return tuple(Diagnostic(issue.line, issue.message, issue.severity)
                 for issue in scene.validate(parsed, common=common))


class PackSources:
    """scene -> level pack parsed with a shared common.dat (prefab sources). Cached per instance."""

    def __init__(self, data_dir: Path | None, common) -> None:
        self.data_dir, self.common, self.packs = data_dir, common, {}

    def __call__(self, scene: int):
        if scene not in self.packs:
            from hbtools import dat
            path = find_file(self.data_dir, f"level{scene}.dat") if self.data_dir else None
            if path is None:
                raise FileNotFoundError(f"level{scene}.dat is missing from the project's Data folder")
            self.packs[scene] = dat.read_dat(path, common=self.common)
        return self.packs[scene]
