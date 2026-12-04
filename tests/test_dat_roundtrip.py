"""Run against a local, unmodified copy of the seven retail DAT files."""
import os
from pathlib import Path
import unittest

import numpy as np

from hbtools.dat import Material, parse_dat, read_dat


PACKS = ("common.dat", *(f"level{number}.dat" for number in range(1, 7)))
REPO = Path(__file__).resolve().parents[1]
DISC_DATA = Path.home() / "Games/Hyperbowl/disc/HyperSrc/Data"


class DatRoundTripTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configured = os.environ.get("HB_DATA")
        candidates = [Path(configured)] if configured else [REPO / "research/original", DISC_DATA]
        for path in candidates:
            if all((path / name).is_file() for name in PACKS):
                cls.data = path
                return
        if configured:
            raise FileNotFoundError(f"HB_DATA requires all seven DAT files at {configured}")
        raise unittest.SkipTest("Supply the seven local retail DAT files with HB_DATA")

    def test_all_retail_packs_round_trip(self):
        common = read_dat(self.data / "common.dat")
        for name in PACKS:
            with self.subTest(pack=name):
                original = (self.data / name).read_bytes()
                parsed = common if name == "common.dat" else parse_dat(original, common=common)
                self.assertGreater(len(parsed.roots), 0)
                self.assertEqual(parsed.to_bytes(), original)

    def test_mutable_fields_survive_serialization(self):
        pack = read_dat(self.data / "level1.dat")
        root = pack.roots[0]
        root.name = "edited_regalley"
        root.matrix[0, 3] = 3.25
        mesh_node = next(node for node in root.walk() if node.mesh is not None)
        mesh_node.mesh.positions[:, 0] += 1
        mesh_node.mesh.recompute_bounds()

        material = next(resource for index, resource in pack.resources.items()
                        if index > len(pack.common.resources) and isinstance(resource, Material)
                        and resource.texture and resource.texture.image)
        texture = material.texture
        replacement = np.tile(np.array([3, 17, 255, 207], dtype="u1"), (2, 4, 1))
        texture.replace_mipmaps([replacement])

        updated = parse_dat(pack.to_bytes(), common=pack.common)
        self.assertEqual(updated.roots[0].name, root.name)
        np.testing.assert_array_equal(updated.roots[0].matrices, root.matrices)
        updated_mesh = next(node.mesh for node in updated.roots[0].walk() if node.mesh is not None)
        np.testing.assert_array_equal(updated_mesh.positions, mesh_node.mesh.positions)
        np.testing.assert_array_equal(updated_mesh.bounds, mesh_node.mesh.bounds)
        updated_material = next(resource for resource in updated.resources.values()
                                if isinstance(resource, Material) and resource.name == material.name)
        np.testing.assert_array_equal(updated_material.texture.mipmaps()[0], replacement)


if __name__ == "__main__":
    unittest.main()
