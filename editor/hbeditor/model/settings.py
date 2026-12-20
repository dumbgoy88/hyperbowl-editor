"""Per-stage gameplay tuning: `parameter <scene> <name> <value>` and `scene_physics <scene> <g> <e> <f>`.

A stage script overrides values that the common script (scene 0) defines. Labels come from what the
names and the shipped values suggest; entries marked `verified=False` have not been tested in-game.
"""
from dataclasses import dataclass, replace
import re
from uuid import uuid4

from .stage import TOKEN, Record, Stage


@dataclass(frozen=True)
class Setting:
    name: str
    label: str
    kind: str            # "int" | "float" | "bool"
    help: str
    unit: str = ""
    minimum: float = -1e6
    maximum: float = 1e6
    verified: bool = False
    inverted: bool = False  # bool shown as its opposite: ticked = script value 0


SETTINGS = (
    Setting("bowl_time", "Roll time limit", "int", "Seconds the player has to roll each ball.",
            "s", 1, 999, verified=True),
    Setting("trackball_force", "Trackball force", "int", "How strongly mouse/trackball motion pushes the ball.",
            minimum=0, maximum=100000, verified=True),
    Setting("hyper_ball_speed", "Hyper ball speed", "float", "Speed scale for the ball (common default 25).",
            minimum=0, maximum=1000),
    Setting("lock_forward", "Camera turns with the ball", "bool",
            "Ticked: the camera swings left and right to follow the ball's direction (like Yosemite).\n"
            "Unticked: the camera always faces straight down the lane and only follows from behind.\n"
            "Before the first push the camera aims at the ball from where the fly-in ended, so make the\n"
            "fly-in end behind the ball.", verified=True, inverted=True),
    Setting("camera_max_aforward", "Camera turn limit", "float",
            "With 'Camera turns with the ball' on: the camera only turns while the ball heads less than this\n"
            "many degrees away from where the camera faces (180 or more: always). Shipped stages use 5 to 10.\n"
            "To keep turning smoothly past straight backwards, turn on Game → Seamless Camera Turning.",
            "°", minimum=0, maximum=360),
    Setting("gutter_x", "Gutter X", "float", "Sideways distance at which the ball counts as a gutter ball."),
    Setting("gutter_y", "Gutter Y", "float", "Height below which the ball counts as in the gutter."),
    Setting("miss_z", "Miss line Z", "float", "Lane position past which a roll counts as finished."),
    Setting("go_auto_off_y", "Fall-off height", "float", "Height below which the ball is taken out of play."),
    Setting("pin_base_radius", "Pin base radius", "float", "Radius used to decide whether a pin still stands.",
            minimum=0, maximum=100),
)
BY_NAME = {setting.name: setting for setting in SETTINGS}
PHYSICS = (("gravity", "Gravity"), ("elasticity", "Bounciness"), ("friction", "Friction"))


@dataclass(frozen=True)
class SettingValue:
    setting: Setting
    value: str | None        # this stage's own token, or None when inherited
    inherited: str | None    # the common script's value
    record_id: str | None


def _tokens(line: str) -> list[str]:
    return TOKEN.findall(line.partition(";")[0])


def parameters(stage: Stage, scene: int) -> dict[str, Record]:
    found = {}
    for record in stage.records:
        tokens = record.tokens
        if record.command == "parameter" and len(tokens) >= 4 and tokens[1] == str(scene):
            found.setdefault(tokens[2], record)
    return found


def common_values(common_text: str) -> dict[str, str]:
    values = {}
    for line in common_text.splitlines():
        tokens = _tokens(line)
        if len(tokens) >= 4 and tokens[0].lower() == "parameter" and tokens[1] == "0":
            values.setdefault(tokens[2], tokens[3])
    return values


def read_settings(stage: Stage, common_text: str = "") -> list[SettingValue]:
    own = parameters(stage, stage.scene_index)
    common = common_values(common_text)
    return [SettingValue(s, own[s.name].tokens[3] if s.name in own else None, common.get(s.name),
                         own[s.name].id if s.name in own else None) for s in SETTINGS]


def format_value(setting: Setting, value: float) -> str:
    if setting.kind in ("int", "bool"):
        return str(int(round(value)))
    text = f"{value:.6g}"
    return text if re.search(r"[.e]", text) else text + ".0"


def replace_token(record: Record, index: int, text: str) -> Record:
    """Replace token `index` (0 = command) keeping all whitespace and comments."""
    matches = list(TOKEN.finditer(record.raw.partition(";")[0]))
    match = matches[index]
    return replace(record, raw=record.raw[:match.start()] + text + record.raw[match.end():])


def set_setting(stage: Stage, name: str, value: float) -> Stage:
    setting = BY_NAME[name]
    text = format_value(setting, value)
    own = parameters(stage, stage.scene_index)
    if name in own:
        return stage.update({own[name].id: replace_token(own[name], 3, text)})
    line = f"parameter\t{stage.scene_index}\t{name}\t{text}"
    return stage.append((Record(uuid4().hex, line),))


def clear_setting(stage: Stage, name: str) -> Stage:
    own = parameters(stage, stage.scene_index)
    return stage.remove({own[name].id}) if name in own else stage


def physics(stage: Stage) -> tuple[Record | None, tuple[str, str, str] | None]:
    for record in stage.records:
        tokens = record.tokens
        if record.command == "scene_physics" and len(tokens) >= 5 and tokens[1] == str(stage.scene_index):
            return record, (tokens[2], tokens[3], tokens[4])
    return None, None


def set_physics(stage: Stage, axis: int, value: float) -> Stage:
    record, values = physics(stage)
    text = f"{value:.6g}"
    if record is None:
        fields = ["20", ".2", ".8"]  # common scene 0 defaults
        fields[axis] = text
        return stage.append((Record(uuid4().hex, f"scene_physics\t{stage.scene_index}\t" + "\t".join(fields)),))
    return stage.update({record.id: replace_token(record, 2 + axis, text)})
