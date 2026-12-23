"""Moving the ball's start point also rewrites the lane's fly-through track that holds it (in-game test 11)."""
from dataclasses import replace
import os
import re
from pathlib import Path
import shutil

import pytest

from hbeditor.model.backend import BACKENDS
from hbeditor.model.native_anims import anim_files, retarget
from hbeditor.model.native_nodes import NodeEdit

DATA = Path(os.environ.get("HB_DATA", ""))

GAF = """ animation x (
   frames[] <
     (frame-number 0;
      pobjects[] <
        (name "real_ball";
         matrix[] <
            1.0 0.0 0.0 0.0;
            0.0 1.0 0.0 0.0;
            0.0 0.0 1.0 0.0;
            0.006908864 0.41922036 39.27752 1.0; >
         rst[] < 0.0 0.0 0.0;  1.0 1.0 1.0;  0.006908864 0.41922036 39.27752;>)>)
     (frame-number 1;
      pobjects[] <
        (name "real_ball";
         matrix[] <
            1.0 0.0 0.0 0.0;
            0.0 1.0 0.0 0.0;
            0.0 0.0 1.0 0.0;
            0.006908864 0.41922036 39.27752 1.0; >
         rst[] < 0.0 0.0 0.0;  1.0 1.0 1.0;  0.006908864 0.41922036 39.27752;>)>) > )
"""


def test_retarget_rewrites_every_frame_of_a_held_track_only():
    text, frames = retarget(GAF, "real_ball", (1., 2., 25.5))
    assert frames == 2
    assert text.count("1 2 25.5 1.0;") == 2 and text.count("1.0 1.0 1.0;  1 2 25.5;") == 2
    assert text.replace("1 2 25.5", "0.006908864 0.41922036 39.27752") == GAF  # nothing else changes
    moving = GAF.replace("39.27752 1.0; >", "30.0 1.0; >", 1)
    assert retarget(moving, "real_ball", (1., 2., 3.)) == (moving, 0)  # an animated track is left alone
    assert retarget(GAF, "other", (1., 2., 3.)) == (GAF, 0)
    assert anim_files("anim_load   regalley_start  -1 1 3 flythru-cam 251\n; anim_load x\n") == ["regalley_start.gaf"]


@pytest.mark.skipif(not (DATA / "RegAlley_start.gaf").is_file(), reason="set HB_DATA to the original disc Data")
def test_moving_the_ball_start_exports_the_lane_start_animation(tmp_path):
    target = tmp_path / "Data"
    target.mkdir()
    for name in ("level1.dat", "common.dat", "v5-regalleyscene1.enc", "v5-commonscenes.enc", "RegAlley_start.gaf"):
        shutil.copy(DATA / name, target / name)
    project = BACKENDS["native"].open_stage(target, 1)
    project = replace(project, node_edits=(NodeEdit("regalley_castle_v1v1/0", (0., .42, 25.), (0., 0., 0.),
                                                    (1., 1., 1.)),))
    files = BACKENDS["native"].export(project)
    gaf = files["RegAlley_start.gaf"].decode("latin-1")
    original = (DATA / "RegAlley_start.gaf").read_text(encoding="latin-1")
    assert "39.27752" not in gaf and gaf.count('name "real_ball"') == original.count('name "real_ball"')
    assert len(gaf.splitlines()) == len(original.splitlines())
    # the fly-through still starts at the pins and now ends 14 units further down the lane, behind the ball
    assert "location 0.013971373 1.4507993 -10.402415;" in gaf
    last = gaf.rsplit("location", 1)[1].split(";")[0].split()
    assert float(last[2]) == pytest.approx(42.334473 + (25. - 39.27752), abs=1e-4)


@pytest.mark.skipif(not (DATA / "level1.dat").is_file(), reason="requires Classic")
def test_spawn_surface_and_solidity(qapp):
    from hbeditor.commands.document import Document
    from hbeditor.model.spawn import spawn_check

    doc = Document(BACKENDS["native"].open_stage(DATA, 1))
    first = spawn_check(doc)
    assert first.node_name == "real_ball" and first.severity == "info"
    ball = next(i for i in doc.node_items().values() if i.label == "real_ball")
    x, y, z = ball.pivot
    raised = replace(doc.project, node_edits=(NodeEdit(ball.path, (x, y + 6, z)),))
    doc.change(raised, "Raise start")

    def distance(issue):
        return float(re.search(r"lands on \S+ ([\d.]+) units", issue.message)[1])

    assert distance(spawn_check(doc)) == pytest.approx(distance(first) + 6)
    doc.change(replace(raised, solidity=tuple((root.name, False) for root in doc.provider.pack.roots)), "Ghost")
    ghost = spawn_check(doc)
    assert ghost.severity == "warning" and "isn't solid" in ghost.message and "nothing solid" in ghost.message
    doc.undo.undo()
    assert spawn_check(doc).severity == "info"


@pytest.mark.skipif(not (DATA / "level3.dat").is_file(), reason="requires High Seas")
def test_spawn_in_rocking_ship(qapp):
    from hbeditor.commands.document import Document
    from hbeditor.model.spawn import spawn_check

    doc = Document(BACKENDS["native"].open_stage(DATA, 4))
    issue = spawn_check(doc)
    assert issue is not None and issue.severity == "info"
    assert doc.reveal_node(issue.node_name)
    assert doc.node_label(next(iter(doc.selection))).casefold() == "real_ball"
