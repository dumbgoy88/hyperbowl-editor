"""Keep a lane's loose GX animations (the *_start.gaf fly-throughs) in step with moved level nodes.

Each lane's opening fly-through (script `anim_load <name>_start ... flythru-cam`) also carries a track for the
ball's start point, `real_ball`, holding it at the shipped position in every frame. The game plays it before
every ball, so a moved `real_ball` in levelN.dat alone has no effect in-game (in-game test 11). Rewriting the
track's translation to the node's new world position makes the move stick.

GAFs are ASCII GX text; only the numbers of the matching tracks change, everything else is kept byte for byte.
"""
import re

import numpy as np

ANIM_LOAD = re.compile(r"^\s*anim_load\s+(\S+)", re.IGNORECASE | re.MULTILINE)
NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def anim_files(script: str) -> list[str]:
    """GAF file names a stage script loads (`anim_load name ...` -> name.gaf)."""
    return [f"{name}.gaf" for name in ANIM_LOAD.findall(script)]


def fmt(value: float) -> str:
    return f"{float(value):.8g}"


def retarget(text: str, node: str, position) -> tuple[str, int]:
    """Set the translation of every frame of `node`'s track (matrix row 4 and rst translation) to `position`.
    Returns (new text, frames changed)."""
    text, count, _ = retarget_held(text, node, position)
    return text, count


def retarget_held(text: str, node: str, position):
    """retarget(), also returning the track's old held position (None when nothing changed)."""
    x, y, z = (fmt(v) for v in position)
    head = re.compile(r'\(\s*name\s+"' + re.escape(node) + r'"\s*;', re.IGNORECASE)
    # The 4th matrix row (row-vector convention: translation, then 1.0) and the rst triple's last vector.
    matrix = re.compile(r"(matrix\[\]\s*<(?:[\s;]*" + NUMBER + r"){12}[\s;]*)(" + NUMBER + r")(\s+)(" + NUMBER
                        + r")(\s+)(" + NUMBER + r")(\s+" + NUMBER + r"\s*;?\s*>)")
    rst = re.compile(r"(rst\[\]\s*<[^;>]*;[^;>]*;\s*)(" + NUMBER + r")(\s+)(" + NUMBER + r")(\s+)(" + NUMBER + r")")
    blocks = []
    for match in head.finditer(text):
        start = match.end()
        following = head.search(text, start)
        end = text.find("(name", start)
        end = len(text) if end < 0 else end
        if following is not None:
            end = min(end, following.start())
        blocks.append((start, end))
    # Only a held track (the same translation in every frame) is retargeted; a real animation is left alone.
    held = {m.group(2, 4, 6) for start, end in blocks for m in [matrix.search(text, start, end)] if m}
    if len(held) != 1:
        return text, 0, None
    old = np.array([float(v) for v in next(iter(held))])
    out, cursor, count = [], 0, 0
    for match in head.finditer(text):
        start = match.end()
        following = head.search(text, start)
        end = text.find("(name", start)
        end = len(text) if end < 0 else end
        if following is not None:
            end = min(end, following.start())
        block = text[start:end]
        block, n_matrix = matrix.subn(lambda m: f"{m[1]}{x}{m[3]}{y}{m[5]}{z}{m[7]}", block, count=1)
        block, n_rst = rst.subn(lambda m: f"{m[1]}{x}{m[3]}{y}{m[5]}{z}", block, count=1)
        if n_matrix or n_rst:
            count += 1
        out.append(text[cursor:start])
        out.append(block)
        cursor = end
    out.append(text[cursor:])
    return "".join(out), count, (old if count else None)


CAMERA = re.compile(r"((?:location|aim)\s+)(" + NUMBER + r")(\s+)(" + NUMBER + r")(\s+)(" + NUMBER + r")")
FRAME = re.compile(r"frame-number\s+(\d+)\s*;")


def shift_camera(text: str, delta) -> str:
    """Ease the fly-through camera onto a moved start: frame 0 unchanged, the last frame moved by `delta`
    (location and aim alike), linearly in between. The tour still begins where it did and now ends behind
    the ball where it really starts."""
    frames = [(int(m[1]), m.start()) for m in FRAME.finditer(text)]
    if not frames:
        return text
    last = max(number for number, _ in frames) or 1
    starts = [start for _, start in frames] + [len(text)]
    out, cursor = [text[:starts[0]]], starts[0]
    for (number, start), end in zip(frames, starts[1:]):
        t = number / last
        out.append(CAMERA.sub(lambda m: f"{m[1]}{fmt(float(m[2]) + t * delta[0])}{m[3]}"
                                        f"{fmt(float(m[4]) + t * delta[1])}{m[5]}{fmt(float(m[6]) + t * delta[2])}",
                              text[start:end]))
        cursor = end
    return "".join(out)


def retarget_files(read, script: str, nodes: dict) -> dict[str, bytes]:
    """read(name) -> (file name, bytes) or None; nodes: node name -> world position.
    Returns {file name: new bytes} for the GAFs that had tracks for any of `nodes`."""
    files = {}
    for name in anim_files(script):
        found = read(name)
        if found is None:
            continue
        filename, data = found
        text = data.decode("latin-1")
        changed = 0
        for node, position in nodes.items():
            position = np.asarray(position, float)
            text, n, old = retarget_held(text, node, position)
            changed += n
            if old is not None and node.casefold() == "real_ball":
                text = shift_camera(text, position - old)  # the fly-through ends behind the ball
        if changed:
            files[filename] = text.encode("latin-1")
    return files
