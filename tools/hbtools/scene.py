"""Lossless HyperBowl Arcade Edition scene script reader and validator."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re
import sys


_XOR = bytes(value ^ 0xFF for value in range(256))
_WHITESPACE = " \t\v\f\r"
_TOKEN = re.compile(r"[^ \t\v\f\r]+")
_INTEGER = re.compile(r"[+-]?[0-9]+")
_FLOAT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
# S = whitespace-delimited string, I = signed decimal, F = binary32, B = 0/1.
_SIGNATURES = {
    "anim_load": "SIIFSI",
    "anim_start_delay": "IISF",
    "animate_uvs": "SFF",
    "auto_stop": "ISFFFFF",
    "auto_stop_behind_camera": "IS",
    "clone": "II",
    "collision_flags": "ISS",
    "declare_scene": "I",
    "door": "ISSIS",
    "flip_event": "IIISIFB",
    "flipper_octree": "III",
    "flipper_parameters": "IS[",
    "flipper_sound": "ISII",
    "force_event": "IIIFFF",
    "group_load": "*",
    "group_to_lod": "I",
    "inmotion": "SI",
    "keep_light": "IS",
    "load": "SIIFSIF",
    "load_light": "SIF",
    "load_material": "SS",
    "material_event_index": "SI",
    "material_physics": "SFF",
    "message": "*",
    "mipmap_max_level": "SI",
    "node_event": "IIIBF[",
    "object": "SSIIIIIBIBIBI",
    "object_is_not_solid": "IS",
    "octree": "III",
    "parameter": "ISS",
    "path": "SII",
    "physics": "SIFFFFFB",
    "placement": "SIISBB",
    "randomoff": "SI",
    "roll_material": "ISSFFFFBFFI",
    "scene_ambient_sound": "IBIFSSFF",
    "scene_physics": "IFFF",
    "set_visible_range": "ISFF",
    "snd_event": "IIIFFFFFBFFF[",
    "snd_grp_event": "IIIFFBIFFFFF[",
    "sound": "IS",
    "static_octree": "III",
    "texture_flip_interval": "SF",
    "water": "IFF",
    "water_parameters": "SIFFFFFFFB",
}

# Argument names per command, used for the editor's property inspector and the docs.
# A trailing "?" marks a name that was guessed (no header comment in the shipped scripts).
# "sounds"/"params" are bracketed lists like "[ 98 100 ]".
FIELDS = {
    "anim_load": ("filename", "index", "scene", "duration", "camera_name", "dindex"),
    "anim_start_delay": ("index", "scene", "name", "duration"),
    "animate_uvs": ("material", "u_speed?", "v_speed?"),
    "auto_stop": ("scene", "name", "a?", "b?", "c?", "d?", "e?"),
    "auto_stop_behind_camera": ("scene", "name"),
    "clone": ("src", "dest"),
    "collision_flags": ("index", "sub_name", "type"),
    "declare_scene": ("scene",),
    "door": ("scene", "difficulty", "hologram", "sound", "short_name"),
    "flip_event": ("scene", "col1", "col2", "flipper", "every", "min_force", "auto"),
    "flipper_octree": ("scene_or_model", "max_levels", "max_triangles"),
    "flipper_parameters": ("scene", "name", "params"),
    "flipper_sound": ("scene", "name", "a?", "sound?"),
    "force_event": ("scene", "col1", "col2", "x?", "y?", "z?"),
    "group_load": ("args",),
    "group_to_lod": ("index",),
    "inmotion": ("name", "scene"),
    "keep_light": ("scene", "light_name"),
    "load": ("filename", "index", "scene", "scale", "camera_name", "dindex", "duration"),
    "load_light": ("filename", "scene", "scale"),
    "load_material": ("file", "name"),
    "material_event_index": ("material", "event_index"),
    "material_physics": ("material", "elasticity?", "friction?"),
    "message": ("text",),
    "mipmap_max_level": ("texture", "level"),
    "node_event": ("scene", "col1", "col2", "flag?", "value?", "params"),
    "object": ("name", "class", "model_index", "col_index1", "col_index2", "col_scene",
               "col_object", "scene_obj", "scene", "auto_insert", "col_level", "lprecomp",
               "event_index"),
    "object_is_not_solid": ("scene", "name"),
    "octree": ("scene_or_model", "max_levels", "max_triangles"),
    "parameter": ("scene", "name", "value"),
    "path": ("name?", "a?", "b?"),
    "physics": ("name", "scene", "mass", "tensor_mass", "elasticity", "friction",
                "dampening", "autocalc"),
    "placement": ("name", "scene", "index", "rep_name", "keep_parent", "in_motion"),
    "randomoff": ("name", "scene"),
    "roll_material": ("scene", "object", "material", "a?", "b?", "c?", "d?", "flag?",
                      "e?", "f?", "g?"),
    "scene_ambient_sound": ("scene", "pan", "index", "volume", "node_location",
                            "go_location", "outer_radius", "inner_radius"),
    "scene_physics": ("scene", "gravity", "elasticity", "friction"),
    "set_visible_range": ("index", "name", "near?", "far?"),
    "snd_event": ("scene", "col1", "col2", "every", "min_force", "min_vol", "max_force",
                  "max_vol", "include_above", "fixed_vol", "inner", "outer", "sounds"),
    "snd_grp_event": ("scene", "col1", "col2", "min_force", "max_force", "include_above",
                      "times", "within", "every", "vol", "inner", "outer", "sounds"),
    "sound": ("index", "file"),
    "static_octree": ("scene_or_model", "max_levels", "max_triangles"),
    "texture_flip_interval": ("texture", "interval"),
    "water": ("scene", "a?", "b?"),
    "water_parameters": ("name", "a?", "b?", "c?", "d?", "e?", "f?", "g?", "h?", "flag?"),
}

_CLASSES = set((
    "CGameObject", "CTrigger", "CBowlingBall", "CBallCamera", "CPin",
    "CGutterTrigger", "CShipRocking", "CFlipper", "CFlowingWater",
))
_SCENE_ARGS = {
    name: 0 for name in (
        "auto_stop", "auto_stop_behind_camera", "flip_event", "flipper_parameters",
        "flipper_sound", "force_event", "keep_light", "node_event", "object_is_not_solid",
        "parameter", "roll_material", "scene_ambient_sound", "scene_physics", "snd_event",
        "snd_grp_event", "static_octree", "water",
    )
}
_SCENE_ARGS.update({
    "anim_load": 2, "anim_start_delay": 1, "inmotion": 1, "load": 2,
    "load_light": 1, "object": 8, "path": 1, "physics": 1, "placement": 1,
    "randomoff": 1, "water_parameters": 1,
})
_MODEL_ARGS = {
    "anim_load": (1,), "anim_start_delay": (0,), "clone": (0,),
    "collision_flags": (0,), "flipper_octree": (0,), "group_to_lod": (0,),
    "object": (2, 3, 4), "octree": (0,), "path": (2,),
    "set_visible_range": (0,),
}
_OBJECT_ARGS = {
    name: 1 for name in (
        "auto_stop", "auto_stop_behind_camera", "flipper_parameters", "flipper_sound",
        "object_is_not_solid", "roll_material",
    )
}
_OBJECT_ARGS.update({
    "flip_event": 3, "inmotion": 0, "path": 0, "physics": 0, "placement": 0,
    "randomoff": 0, "scene_ambient_sound": 5, "water_parameters": 0,
})
_SOUND_ARGS = {"door": 3, "flipper_sound": 3, "roll_material": 10, "scene_ambient_sound": 2}
_SHIPPED_SCRIPT_NAMES = {
    "v5-regalleyscene1": 1, "v5-romanscene2": 2, "v5-shipscene4": 3,
    "v5-sanfranciscoscene5": 4, "v5-forestscene3": 5, "v5-tokyoscene6": 6,
}


def decode(data: bytes) -> bytes:
    """Return the raw decoded bytes, including any terminal 0xFF byte."""
    return data.translate(_XOR)


def encode(data: bytes) -> bytes:
    """Encode every byte by XOR with 0xFF."""
    return data.translate(_XOR)


@dataclass(frozen=True)
class SceneLine:
    number: int
    indentation: str
    command: str | None
    args: tuple[str, ...]
    separators: tuple[str, ...]
    trailing_space: str
    comment: str
    newline: str


@dataclass(frozen=True)
class SceneScript:
    lines: tuple[SceneLine, ...]


@dataclass(frozen=True)
class Diagnostic:
    line: int
    severity: str
    message: str


def parse(data: bytes) -> SceneScript:
    """Parse plaintext bytes using a one-to-one Latin-1 representation."""
    physical_lines = data.decode("latin-1").split("\n")
    lines = []
    for number, original in enumerate(physical_lines, 1):
        newline = "\n" if number < len(physical_lines) else ""
        if newline and original.endswith("\r"):
            original, newline = original[:-1], "\r\n"
        if not original and not newline:
            continue
        code, marker, comment = original.partition(";")
        leading = code[:len(code) - len(code.lstrip(_WHITESPACE))]
        tokens = tuple(_TOKEN.finditer(code))
        if not tokens:
            lines.append(SceneLine(number, leading, None, (), (), "", marker + comment, newline))
            continue
        command, *args = (token.group() for token in tokens)
        separators = tuple(
            code[left.end():right.start()] for left, right in zip(tokens, tokens[1:])
        )
        lines.append(SceneLine(number, leading, command, tuple(args), separators,
                               code[tokens[-1].end():], marker + comment, newline))
    return SceneScript(tuple(lines))


def serialize(script: SceneScript) -> bytes:
    """Serialize, reusing the original separators for unchanged argument positions."""
    parts = []
    for line in script.lines:
        parts.append(line.indentation)
        if line.command is not None:
            parts.append(line.command)
            for index, arg in enumerate(line.args):
                parts.extend((line.separators[index] if index < len(line.separators) else " ", arg))
            parts.append(line.trailing_space)
        parts.extend((line.comment, line.newline))
    return "".join(parts).encode("latin-1")


def _number(token, kind, allow_suffix=False):
    if kind == "S":
        return token
    if kind == "F":
        if allow_suffix and token.endswith(("f", "F")):
            token = token[:-1]
        if _FLOAT.fullmatch(token):
            value = float(token)
            if math.isfinite(value) and abs(value) <= 3.4028234663852886e38:
                return value
        raise ValueError(f"{token!r} is not a finite binary32 number")
    if _INTEGER.fullmatch(token) and len(token.lstrip("+-").lstrip("0")) <= 10:
        # Strip leading zeros before converting so very long padding cannot hit Python's digit limit.
        number = int(token.lstrip("+-").lstrip("0") or "0")
        number = -number if token.startswith("-") else number
        if kind == "B":
            if number in (0, 1):
                return number
        elif -(2**31) <= number < 2**31:
            return number
    raise ValueError(f"{token!r} is not {'0 or 1' if kind == 'B' else 'a signed 32-bit integer'}")


def _arguments(command, args, warn):
    signature = _SIGNATURES[command]
    if signature == "*":
        return args
    bracketed = signature.endswith("[")
    if bracketed:
        signature = signature[:-1]
    if command == "water_parameters" and len(args) > len(signature):
        signature += "FFFFFFFFFF"
    if len(args) < len(signature) or (not bracketed and len(args) != len(signature)):
        raise ValueError(f"expected {'at least ' if bracketed else ''}{len(signature)} arguments, got {len(args)}")
    values = tuple(
        _number(token, kind, index == len(args) - 1)
        for index, (token, kind) in enumerate(zip(args, signature))
    )
    if command == "water_parameters" and len(values) != (20 if values[9] else 10):
        raise ValueError("the final flag controls whether ten additional floats are required")
    if not bracketed:
        return values
    tail = args[len(signature):]
    if len(tail) < 2 or not tail[0].startswith("[") or tail[-1] != "]":
        raise ValueError("expected a list enclosed by separate [ and ] tokens")
    if tail[0] != "[":
        warn(f"{command} discards {tail[0]!r} as the opening list token")
    items = tail[1:-1]
    if command != "flipper_parameters":
        return (*values, tuple(_number(item, "I") for item in items))
    frames = []
    index = 0
    option_types = {"auto": "F", "loop": "I", "visible": "B"}
    while index < len(items):
        token = items[index]
        if token in option_types:
            if index + 1 == len(items):
                raise ValueError(f"missing value for {token}")
            _number(items[index + 1], option_types[token])
            index += 2
        else:
            frames.append(_number(token, "I"))
            index += 1
    if len(frames) > 10:
        raise ValueError("at most ten flipper frames fit in the frame array")
    return (*values, tuple(frames))


def _commands(script, report):
    for line in script.lines:
        command = line.command
        if command is None or (command == "\xff" and line is script.lines[-1] and not line.args):
            continue
        if command.startswith("#"):
            report(line.number, f"{command!r} is an ignored unknown command in the game", "warning")
            continue
        if command == "mipmap_max_leve":
            report(line.number, "shipped typo mipmap_max_leve is ignored by the game", "warning")
            continue
        if command not in _SIGNATURES:
            report(line.number, f"unknown command {command!r}")
            continue
        raw_line = serialize(SceneScript((line,)))
        if len(raw_line.removesuffix(b"\n")) > 1022:
            report(line.number, "encoded input line exceeds the safe 1022-byte limit")
        if not line.newline:
            report(line.number, "command has no final LF and the game can discard it", "warning")
        try:
            values = _arguments(command, line.args,
                                lambda message: report(line.number, message, "warning"))
        except ValueError as error:
            report(line.number, f"{command}: {error}")
        else:
            yield line.number, command, values


def _disabled_models(script):
    disabled = set()
    for line in script.lines:
        if line.command is not None:
            continue
        tokens = line.comment[1:].lstrip().split()
        if len(tokens) == 8 and tokens[0] == "load":
            try:
                disabled.add(_number(tokens[2], "I"))
            except ValueError:
                pass
    return disabled


def _lookup_commands(state, script, report, assets):
    scenes, models, sounds, objects = state
    commands = tuple(_commands(script, report))
    disabled_models = _disabled_models(script)
    later_objects = {(args[8], args[0]) for _, command, args in commands if command == "object"}
    all_sounds = sounds | {args[0] for _, command, args in commands if command == "sound"}
    roll_counts = Counter()
    auto_stop_counts = Counter()
    for number, command, args in commands:
        def error(message):
            report(number, message)

        def before(value, space, kind, lower, upper, absent="error"):
            if not lower <= value <= upper:
                error(f"{kind} index {value} outside {lower}..{upper}")
            elif value not in space:
                report(number, f"{kind} index {value} is used before definition", absent)

        if command in _SCENE_ARGS:
            scene = args[_SCENE_ARGS[command]]
            scene_optional = (
                command == "load" and args[1] != -1
                or command in ("anim_load", "anim_start_delay") and args[_MODEL_ARGS[command][0]] != -1
            )
            if not (scene_optional and scene == -1):
                before(scene, scenes, "scene", 0, 127)
        if command in _MODEL_ARGS:
            for position in _MODEL_ARGS[command]:
                model = args[position]
                if model == -1 and command in ("anim_load", "anim_start_delay", "object"):
                    continue
                severity = "warning" if model in disabled_models else "error"
                before(model, models, "model", 0, 1023, severity)
        if command in _OBJECT_ARGS:
            name = args[_OBJECT_ARGS[command]]
            if not (command in ("scene_ambient_sound", "flip_event") and name == "none"):
                if (scene, name) not in objects:
                    severity = "warning" if command == "inmotion" and (scene, name) in later_objects else "error"
                    report(number, f"object {name!r} in scene {scene} is used before definition", severity)
        if command in _SOUND_ARGS:
            before(args[_SOUND_ARGS[command]], all_sounds, "sound", 0, 255, "warning")
        if command in ("snd_event", "snd_grp_event"):
            for sound in args[-1]:
                before(sound, all_sounds, "sound", 0, 255, "warning")

        if command == "declare_scene":
            index = args[0]
            if not 0 <= index <= 127:
                error(f"scene index {index} outside 0..127")
            elif index in scenes:
                error(f"scene index {index} is already defined")
            else:
                scenes.add(index)
        elif command == "sound":
            if not 0 <= args[0] <= 255:
                error(f"sound index {args[0]} outside 0..255")
            else:
                sounds.add(args[0])
        elif command == "object":
            if args[1] not in _CLASSES:
                error(f"unknown or unimplemented object class {args[1]!r}")
            if not -1 <= args[12] <= 400:
                error(f"object event index {args[12]} outside -1..400")
            if (scene, args[0]) in objects:
                error(f"object {args[0]!r} is already defined in scene {scene}")
            objects.add((scene, args[0]))
        elif command == "collision_flags" and args[2] not in ("RADIUS", "BBOX", "GEOMETRY"):
            error(f"unknown collision type {args[2]!r}")
        elif command == "door" and not 0 <= args[0] <= 7:
            error(f"door index {args[0]} outside 0..7")
        elif command == "flipper_sound" and not 0 <= args[2] <= 9:
            error(f"flipper sound slot {args[2]} outside 0..9")
        elif command == "node_event":
            if not args[-1]:
                error("node_event requires at least one model index")
            for index in args[-1]:
                before(index, models, "model", 0, 1023)
        elif command == "auto_stop":
            auto_stop_counts[(scene, args[1])] += 1
            if auto_stop_counts[(scene, args[1])] > 4:
                error(f"object {args[1]!r} exceeds four auto-stop rules")
        elif command == "roll_material":
            roll_counts[(scene, args[1])] += 1
            if roll_counts[(scene, args[1])] > 25:
                error(f"object {args[1]!r} exceeds 25 roll material entries")

        destinations = ()
        if command == "load":
            destinations = (args[1], args[5]) if args[4] != "none" else (args[1],)
        elif command == "anim_load" and args[4] != "none":
            destinations = (args[5],)
        elif command == "clone":
            destinations = (args[1],)
        for index in destinations:
            if index == -1 and command == "load":
                continue
            if not 0 <= index <= 1023:
                error(f"model index {index} outside 0..1023")
            elif index in models:
                error(f"model index {index} is already defined")
            else:
                models.add(index)

        asset_positions = {
            "load": 0, "anim_load": 0, "placement": 3, "door": 2, "collision_flags": 1,
            "anim_start_delay": 2, "set_visible_range": 1, "keep_light": 1,
            "scene_ambient_sound": 4,
        }
        if assets and command in asset_positions:
            position = asset_positions[command]
            name = args[position]
            if name not in ("none", "top") and not assets.contains(name):
                severity = "error" if command in ("door", "collision_flags") else "warning"
                report(number, f"{command} name {name!r} absent from scanned DAT names and loose assets",
                       severity)


class _Assets:
    def __init__(self, packs, loose_dir):
        self.packs = tuple(Path(path).read_bytes().lower() for path in packs)
        self.loose = set()
        if loose_dir is not None:
            self.loose = {path.stem.lower() for path in Path(loose_dir).iterdir()
                          if path.suffix.lower() in (".gaf", ".grp", ".gof", ".lgt", ".gmf")}
        self.cache = {}

    def contains(self, name):
        name = name.lower()
        if name not in self.cache:
            terminated = name.encode("latin-1") + b"\0"
            self.cache[name] = name in self.loose or any(
                self._has_name(pack, terminated) for pack in self.packs
            )
        return self.cache[name]

    @staticmethod
    def _has_name(pack, terminated):
        start = pack.find(terminated)
        while start >= 0:
            if start == 0 or pack[start - 1] not in b"abcdefghijklmnopqrstuvwxyz0123456789_-":
                return True
            start = pack.find(terminated, start + 1)
        return False


def validate(script: SceneScript, *, common: SceneScript | None = None,
             packs=(), loose_dir=None) -> tuple[Diagnostic, ...]:
    """Validate in script order, optionally with common-script definitions and DAT scans."""
    diagnostics = []

    def report(number, message, severity="error"):
        diagnostics.append(Diagnostic(number, severity, message))

    state = (set(), set(), set(), set())
    if common is not None:
        def ignore(*_):
            pass
        _lookup_commands(state, common, ignore, None)
    assets = _Assets(packs, loose_dir) if packs or loose_dir is not None else None
    _lookup_commands(state, script, report, assets)
    return tuple(sorted(diagnostics, key=lambda diagnostic: diagnostic.line))


def read(path: Path) -> SceneScript:
    data = path.read_bytes()
    return parse(decode(data) if path.suffix.lower() == ".enc" else data)


def _nearby(path, pattern):
    for directory in (path.parent, path.parent.parent / "original"):
        if directory.is_dir():
            match = next((entry for entry in directory.iterdir()
                          if entry.name.casefold() == pattern.casefold()), None)
            if match is not None:
                return match
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("decode", "encode", "validate", "dump-json"):
        subparser = commands.add_parser(command)
        subparser.add_argument("file", type=Path)
        if command in ("decode", "encode"):
            subparser.add_argument("-o", "--output", type=Path)
        if command == "validate":
            subparser.add_argument("--common", type=Path)
            subparser.add_argument("--dat", type=Path, action="append",
                                   help="DAT pack to scan, repeatable")
            subparser.add_argument("--loose-dir", type=Path,
                                   help="directory containing optional loose GX assets")
    args = parser.parse_args(argv)

    try:
        if args.command in ("encode", "decode"):
            data = (encode if args.command == "encode" else decode)(args.file.read_bytes())
            if args.output:
                args.output.write_bytes(data)
            else:
                sys.stdout.buffer.write(data)
            return 0

        script = read(args.file)
        if args.command == "dump-json":
            print(json.dumps(asdict(script), indent=2))
            return 0

        stage = _SHIPPED_SCRIPT_NAMES.get(args.file.stem.casefold())
        is_common = args.file.stem.casefold() == "v5-commonscenes"
        common = args.common
        if common is None and not is_common:
            common = (_nearby(args.file, "v5-commonscenes.enc")
                      or _nearby(args.file, "v5-commonscenes.txt"))
        packs = args.dat
        if packs is None:
            names = ["common.dat"]
            if stage is not None:
                names.append(f"level{stage}.dat")
            packs = [match for name in names if (match := _nearby(args.file, name))]
        diagnostics = validate(script, common=read(common) if common else None,
                               packs=packs, loose_dir=args.loose_dir)
        for diagnostic in diagnostics:
            print(f"{args.file}:{diagnostic.line}: {diagnostic.severity}: {diagnostic.message}",
                  file=sys.stderr)
        return int(any(diagnostic.severity == "error" for diagnostic in diagnostics))
    except OSError as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    sys.exit(main())
