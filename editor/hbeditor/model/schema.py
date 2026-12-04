"""Property definitions for known native and demo commands."""
from dataclasses import dataclass
from functools import lru_cache
import math

Value = int | float | str | tuple[float, ...]


@dataclass(frozen=True)
class Field:
    name: str
    kind: str = "string"
    choices: tuple[str, ...] = ()

    @property
    def width(self) -> int:
        return 3 if self.kind in ("vec3", "color") else 1

    def decode(self, tokens: tuple[str, ...]) -> Value:
        if len(tokens) != self.width:
            raise ValueError(f"{self.name} requires {self.width} value(s)")
        if self.kind == "int":
            return int(tokens[0])
        if self.kind in ("float", "vec3", "color"):
            numbers = tuple(float(token.rstrip("fF")) for token in tokens)
            if not all(map(math.isfinite, numbers)):
                raise ValueError(f"{self.name} must be finite")
            if self.kind == "color" and not all(0 <= n <= 1 for n in numbers):
                raise ValueError(f"{self.name} must use RGB values between 0 and 1")
            return numbers[0] if self.kind == "float" else numbers
        if self.kind == "enum" and tokens[0] not in self.choices:
            raise ValueError(f"{self.name} must be one of {', '.join(self.choices)}")
        return tokens[0]

    def encode(self, value: Value) -> tuple[str, ...]:
        values = value if isinstance(value, tuple) else (value,)
        tokens = tuple(format(item, ".9g") if isinstance(item, float) else str(item)
                       for item in values)
        if any(not token or any(c.isspace() or c == ";" for c in token) for token in tokens):
            raise ValueError(f"{self.name} must contain single script tokens")
        self.decode(tokens)
        return tokens


def fields(spec: str) -> tuple[Field, ...]:
    return tuple(Field(*item.split(":")) for item in spec.split("|"))


SCHEMA = {
    "declare_scene": fields("Scene:int"),
    "load": fields("Model|Index:int|Scene:int|Scale:float|Camera|Display index:int|Duration:float"),
    "object": fields("Name|Class|Model index:int|Collision model 1:int|Collision model 2:int|"
                     "Scene collision:int|Object collision:int|Scene object:int|Scene:int|"
                     "Auto insert:int|Collision level:int|Precompute lighting:int|Event index:int"),
    "placement": fields("Object|Scene:int|Model index:int|Marker|Flag 1:int|Flag 2:int"),
    "physics": fields("Object|Scene:int|Parameter 1:float|Parameter 2:float|Parameter 3:float|"
                      "Parameter 4:float|Parameter 5:float|Flag:int"),
    "sound": fields("Index:int|File"),
    "load_light": fields("Light|Scene:int|Scale:float"),
    "keep_light": fields("Scene:int|Light"),
    "door": fields("Scene:int|Difficulty|Hologram|Sound:int|Label"),
    "entity": (
        Field("Name"), Field("Model"), Field("Type", "enum", ("Static", "Dynamic", "Prop")),
        Field("Position", "vec3"), Field("Rotation", "vec3"), Field("Scale", "vec3"),
        Field("Tint", "color"),
    ),
}

GROUPS = {
    "load": "Models", "object": "Objects", "entity": "Objects", "placement": "Placements",
    "load_light": "Lights", "keep_light": "Lights", "sound": "Sounds", "door": "Doors",
    "physics": "Physics", "scene_physics": "Physics",
    "scene_ambient_sound": "Sounds", "snd_event": "Sounds", "snd_grp_event": "Sounds",
}


@lru_cache(maxsize=None)
def command_fields(command: str) -> tuple[Field, ...]:
    """Project the native command metadata into inspector controls."""
    if command == "entity":
        return SCHEMA[command]
    try:
        from hbtools.scene import FIELDS, _SIGNATURES
    except ImportError as error:
        if error.name not in ("hbtools", "hbtools.scene"):
            raise
        return SCHEMA.get(command, ())
    kinds = {"S": "string", "I": "int", "F": "float", "B": "enum"}
    names = FIELDS.get(command, ())
    types = _SIGNATURES.get(command, "").rstrip("[")
    result = []
    for name, kind in zip(names, types):
        if kind not in kinds:
            continue
        label = LABELS.get((command, name)) or name.rstrip("?").replace("_", " ").capitalize() + (
            " (?)" if name.endswith("?") else "")
        if (command, name) == ("object", "class"):
            result.append(Field(label, "enum", OBJECT_CLASSES))
        else:
            result.append(Field(label, kinds[kind], ("0", "1") if kind == "B" else ()))
    return tuple(result)


# C++ classes the engine accepts in `object` lines (from the exe's RTTI / CSceneLoader).
OBJECT_CLASSES = ("CGameObject", "CTrigger", "CBowlingBall", "CBallCamera", "CPin", "CGutterTrigger",
                  "CShipRocking", "CFlipper", "CFlowingWater")
# Friendlier labels for the commonest fields; names ending in "(?)" are not understood yet.
LABELS = {
    ("object", "model_index"): "Model index",
    ("object", "col_index1"): "Collision model",
    ("object", "col_index2"): "Collision model 2",
    ("object", "col_scene"): "Collision scene",
    ("object", "col_object"): "Collision object",
    ("object", "scene_obj"): "Scene object",
    ("object", "auto_insert"): "Insert automatically",
    ("object", "col_level"): "Collision level",
    ("object", "lprecomp"): "Precomputed lighting",
    ("object", "event_index"): "Event index",
    ("placement", "index"): "Model index",
    ("placement", "rep_name"): "Level node",
    ("placement", "keep_parent"): "Keep parent",
    ("placement", "in_motion"): "In motion",
    ("physics", "tensor_mass"): "Rotational mass",
    ("physics", "elasticity"): "Bounciness",
    ("physics", "dampening"): "Damping",
    ("physics", "autocalc"): "Auto-calculate",
}
