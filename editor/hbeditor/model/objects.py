"""Group the script lines that describe one game object (Pin1, Bowling_Ball, Cannonball_3, ...)."""
from .stage import TOKEN, Record, Stage

# Lines whose first argument is the object's name, in display order.
OBJECT_COMMANDS = ("object", "placement", "physics", "inmotion", "randomoff", "auto_stop",
                   "object_is_not_solid", "set_visible_range")
SECTION_TITLES = {
    "object": "Object", "placement": "Placement", "physics": "Physics", "inmotion": "In motion",
    "randomoff": "Random off", "auto_stop": "Auto stop", "object_is_not_solid": "Not solid",
    "set_visible_range": "Visible range",
}
# Commands whose object name is the 2nd argument (the 1st is a scene/index number).
_NAME_SECOND = {"auto_stop", "object_is_not_solid", "set_visible_range"}


def object_name(record: Record) -> str | None:
    tokens = record.tokens
    if record.command not in OBJECT_COMMANDS or len(tokens) < 2:
        return None
    if record.command in _NAME_SECOND:
        return tokens[2] if len(tokens) > 2 else None
    return tokens[1]


def related_records(stage: Stage, name: str) -> list[Record]:
    key = name.casefold()
    found = [r for r in stage.records if (object_name(r) or "").casefold() == key]
    return sorted(found, key=lambda r: OBJECT_COMMANDS.index(r.command))


def model_name(stage_text: str, common_text: str, index: str) -> str | None:
    """Resolve an object's model index through the `load` lines (stage first, then common)."""
    for text, origin in ((stage_text, "this stage"), (common_text, "common")):
        for line in text.splitlines():
            tokens = TOKEN.findall(line.partition(";")[0])
            if len(tokens) >= 3 and tokens[0].lower() == "load" and tokens[2] == index:
                return f"{tokens[1]} ({origin})"
    return None
