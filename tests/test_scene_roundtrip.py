"""Check scene editing and the original local fixture set when available."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hbtools import scene


ORIGINAL = Path(__file__).resolve().parents[1] / "research" / "original"
SHIPPED = {
    "v5-commonscenes.enc": None,
    "v5-regalleyscene1.enc": 1,
    "v5-romanscene2.enc": 2,
    "v5-shipscene4.enc": 3,
    "v5-sanfranciscoscene5.enc": 4,
    "v5-forestscene3.enc": 5,
    "v5-tokyoscene6.enc": 6,
}


class SceneTests(unittest.TestCase):
    def test_preserves_layout_and_allows_a_local_edit(self):
        original = b"; comment\r\n\tparameter  7\tbowl_time  21  ; seconds\n \t\n\xff"
        script = scene.parse(original)
        self.assertEqual(scene.serialize(script), original)
        updated = replace(script.lines[1], args=("7", "bowl_time", "35"))
        edited = replace(script, lines=(script.lines[0], updated, *script.lines[2:]))
        self.assertEqual(scene.serialize(edited), original.replace(b"21", b"35"))
        self.assertEqual(scene.decode(scene.encode(original)), original)

    def test_validates_order_types_and_asset_references(self):
        source = (
            b"declare_scene 7\n"
            b"octree 42 3 30\n"
            b"load deck 42 -1 1 none -1 0\n"
            b"collision_flags 42 deck_mesh GEOMETRY\n"
            b"collision_flags 42 mesh GEOMETRY\n"
            b"object Ball CGameObject 42 -1 -1 -1 1 0 7 1 2 0 1\n"
            b"physics Ball 7 80 80 .2 .6 broke 1\n"
            b"anim_start_delay 42 -1 top 30.0f\n"
            b"node_event 7 1 5 0 0 [ ]\n"
        )
        with TemporaryDirectory() as directory:
            pack = Path(directory) / "level7.dat"
            pack.write_bytes(b"\0deck\0deck_mesh\0")
            diagnostics = scene.validate(scene.parse(source), packs=[pack])
        self.assertEqual([(item.line, item.severity) for item in diagnostics],
                         [(2, "error"), (5, "error"), (7, "error"), (9, "error")])
        self.assertIn("used before definition", diagnostics[0].message)
        self.assertIn("scanned DAT names", diagnostics[1].message)

    def test_all_seven_shipped_round_trip_and_validate(self):
        if not (ORIGINAL / "v5-commonscenes.enc").is_file():
            self.skipTest("local original-game fixtures are not present")
        common_path = ORIGINAL / "v5-commonscenes.enc"
        common = scene.read(common_path)
        for filename, stage in SHIPPED.items():
            with self.subTest(file=filename):
                encoded = (ORIGINAL / filename).read_bytes()
                parsed = scene.parse(scene.decode(encoded))
                self.assertEqual(scene.encode(scene.serialize(parsed)), encoded)
                packs = [ORIGINAL / "common.dat"]
                if stage is not None:
                    packs.append(ORIGINAL / f"level{stage}.dat")
                diagnostics = scene.validate(parsed, common=common if stage else None, packs=packs)
                self.assertEqual([item for item in diagnostics if item.severity == "error"], [])


if __name__ == "__main__":
    unittest.main()
