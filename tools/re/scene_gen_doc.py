"""Generate the command table in docs/format-scene.md from hbtools.scene + the exe dispatch."""
import argparse
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from hbtools import scene  # noqa: E402
from scene_dispatch import commands  # noqa: E402

KIND = {"S": "str", "I": "int", "F": "float", "B": "0/1", "[": "[list]", "*": "rest of line"}


def table(exe: Path, scripts: list[Path]) -> str:
    handlers = {name: handler for name, _, handler in commands(exe)}
    uses = {}
    for path in scripts:
        for line in scene.decode(path.read_bytes()).decode("latin1").splitlines():
            tok = line.split(";", 1)[0].split()
            if tok:
                uses[tok[0]] = uses.get(tok[0], 0) + 1
    rows = ["| command | handler | uses | arguments |", "|---|---|---|---|"]
    for name in sorted(scene._SIGNATURES):
        sig = scene._SIGNATURES[name]
        fields = scene.FIELDS.get(name, ())
        args = ", ".join(f"`{f}`:{KIND.get(k, k)}" for f, k in zip(fields, sig))
        h = handlers.get(name)
        rows.append(f"| `{name}` | {h:#x} | {uses.get(name, 0)} | {args} |" if h else
                    f"| `{name}` | ? | {uses.get(name, 0)} | {args} |")
    return "\n".join(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe", type=Path)
    p.add_argument("scripts", type=Path, nargs="+")
    a = p.parse_args()
    print(table(a.exe, a.scripts))
