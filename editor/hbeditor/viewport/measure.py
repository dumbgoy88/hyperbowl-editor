"""Ruler readout in editor (Y-up) coordinates."""
from math import atan2, degrees, hypot

import numpy as np

from hbtools.importers import UNITS
from hbtools.reference import BALL_RADIUS
from ..model.native_nodes import subtree_bounds


def ball_diameter(common):
    ball = next((node for node in common.roots if node.name.casefold() == "ball_c"), None) if common else None
    if ball is not None:
        bounds = subtree_bounds(ball, np.asarray(ball.matrix))
        if bounds is not None:
            diameter = max(bounds[1] - bounds[0])
            if diameter > 0:
                return diameter, "common.dat"
    return 2 * BALL_RADIUS, "scale reference"


def readout(start, end, ball):
    dx, rise, dz = np.subtract(end, start)
    run = hypot(dx, dz)
    distance = hypot(rise, run)
    grade = f"{100 * rise / run:+.1f}%" if run else ("vertical" if rise else "—")
    angle = f"{degrees(atan2(rise, run)):+.1f}°" if distance else "—"
    diameter, source = ball
    return (f"{distance:.2f} units · ≈ {distance / UNITS['inches']:.1f} in",
            f"{distance / diameter:.1f} balls (Ø {diameter:.3f} · {source})",
            f"Rise {rise:+.2f} · Run {run:.2f} · Grade {grade} ({angle})")
