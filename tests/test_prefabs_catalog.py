"""Validate shipped prefab metadata, with optional checks against the retail packs."""
import json
import math
import os
from pathlib import Path
import re

import pytest

import hbeditor
from hbtools.dat import read_dat

CATALOG = Path(hbeditor.__file__).parent / "data" / "prefabs.json"
CATEGORIES = ("Bowling", "Classic", "Rome", "High Seas", "San Francisco 2099", "Yosemite", "Tokyo")


def test_catalog_schema():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    assert catalog["version"] == 1
    entries = catalog["prefabs"]
    assert isinstance(entries, list)
    assert len({p["id"] for p in entries}) == len(entries)
    assert len({(p["scene"], p["path"]) for p in entries}) == len(entries)
    assert {p["category"] for p in entries} == set(CATEGORIES)
    for p in entries:
        assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p["id"])
        assert type(p["scene"]) is int and 0 <= p["scene"] < len(CATEGORIES)
        assert p["category"] == CATEGORIES[p["scene"]]
        assert re.fullmatch(r"[^/]+(?:/(?:0|[1-9][0-9]*))*", p["path"])
        assert all(isinstance(p[k], str) and p[k].strip() for k in ("label", "node"))
        assert isinstance(p["tags"], list) and p["tags"]
        assert all(isinstance(tag, str) and tag.strip() for tag in p["tags"])
        assert type(p["tris"]) is int and p["tris"] > 0
        assert isinstance(p["size"], list) and len(p["size"]) == 3
        assert all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in p["size"])
        assert max(p["size"]) > 0
        assert isinstance(p.get("animated", False), bool)


def test_catalog_retail_paths():
    location = os.environ.get("HB_DATA")
    if not location or not (Path(location) / "common.dat").is_file():
        pytest.skip("Retail packs unavailable (set HB_DATA)")
    directory = Path(location)
    common = read_dat(directory / "common.dat")
    entries = json.loads(CATALOG.read_text(encoding="utf-8"))["prefabs"]
    for scene in range(len(CATEGORIES)):
        pack = read_dat(directory / f"level{scene}.dat", common=common) if scene else common
        for p in (item for item in entries if item["scene"] == scene):
            root_name, *indices = p["path"].split("/")
            roots = [node for node in pack.roots if node.name == root_name]
            root_count = len(roots)
            assert root_count == 1, p["id"]
            node = roots[0]
            for index in map(int, indices):
                if index >= len(node.children) or node.children[index] is None:
                    pytest.fail(f"Missing child in {p['id']} at {p['path']}")
                node = node.children[index]
            name = node.name
            assert name == p["node"], p["id"]
            animated = any(n.animation is not None or n.playback.track is not None for n in node.walk())
            assert animated == p.get("animated", False), p["id"]
