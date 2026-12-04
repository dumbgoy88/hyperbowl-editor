"""Inventory placeable scene nodes, including their descendants' geometry."""
import argparse
import json
from pathlib import Path

import numpy as np

from .dat import read_dat


def survey_pack(scene, pack):
    """Measure each subtree in its original world pose, preserving child slot indices."""
    rows = []

    def visit(node, path, depth, parent):
        world = parent @ node.matrix
        animated = node.animation is not None or node.playback.track is not None
        children = [(i, c) for i, c in enumerate(node.children) if c is not None]
        row = dict(scene=scene, path=path, node=node.name, depth=depth,
                   animated=animated, children=len(children))
        rows.append(row)
        tris = 0
        lower = np.full(3, np.inf)
        upper = -lower
        if node.mesh is not None and len(node.mesh.positions):
            points = node.mesh.positions @ world[:3, :3].T + world[:3, 3]
            lower, upper = points.min(axis=0), points.max(axis=0)
            tris = sum(max(0, len(p.corners) - 2) for p in node.mesh.polygons)
        for index, child in children:
            count, lo, hi = visit(child, f"{path}/{index}", depth + 1, world)
            tris += count
            lower = np.minimum(lower, lo)
            upper = np.maximum(upper, hi)
        size = upper - lower if np.isfinite(lower).all() else np.zeros(3)
        row.update(tris=tris, size=size.round(4).tolist())
        return tris, lower, upper

    for root in pack.roots:
        visit(root, root.name, 0, np.eye(4))
    return rows


def survey(data_dir):
    common = read_dat(data_dir / "common.dat")
    yield from survey_pack(0, common)
    for scene in range(1, 7):
        yield from survey_pack(scene, read_dat(data_dir / f"level{scene}.dat", common=common))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    rows = survey(args.data_dir)
    if args.json:
        print(json.dumps(list(rows), separators=(",", ":"), allow_nan=False))
    else:
        print("scene\tpath\tnode\tdepth\ttris\tsize (XYZ)\tanimated\tchildren")
        for row in rows:
            size = " ".join(f"{value:.4g}" for value in row["size"])
            print("{scene}\t{path}\t{node}\t{depth}\t{tris}\t".format(**row)
                  + f"{size}\t{int(row['animated'])}\t{row['children']}")


if __name__ == "__main__":
    main()
