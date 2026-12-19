"""Round trips and conflict checks using temporary native projects."""

import json
from dataclasses import asdict
from unittest import TestCase
from uuid import uuid4

import numpy as np

import test_projects
from intersection import intersections
from models import Models, matrix
from native_scene import read_tile
from studio import Scene, Studio
from tile_format import Asset, compile_tile, terrain
from world_format import Placement, transformed


class StudioTests(TestCase):
    setUp = test_projects.EditorTests.setUp

    def test_sloped_model_transform_survives_export(self):
        for roll in (4.5, -17, 90, -90):
            a = Asset(self.asset, 19, 14, 5, 87.94, (0.25, 1.36, 5.42), pitch=2.45, roll=roll)
            self.path.write_bytes(compile_tile(str(uuid4()), [a], self.db.library, terrain([])))
            _, rows = read_tile(self.path)
            np.testing.assert_allclose(matrix(rows[0]), matrix(a), atol=0.00001)
            np.testing.assert_allclose(matrix(a) @ [1, 2, 3, 1], next(transformed(a, [(1, 2, 3)])), atol=1e-6)

    def test_extraction_preserves_heights_and_paint(self):
        studio = Studio(self.db)
        original = self.path.read_bytes()
        d = studio.create("Garden", "linked:" + self.tile, extract=True)
        self.assertEqual(Scene(studio, d).objects[0].z, 5)
        self.assertEqual(d["assets"][0]["colors"], {"leaves": "ff8844ff"})
        self.assertEqual(studio.export(d, "Export", False)["generated_tiles"], 1)
        self.assertEqual(self.path.read_bytes(), original)
        world = next(self.root.glob("Worlds/*/*.world"))
        copy = Studio(self.db)
        item = next(key for key, f in copy.sources.items() if f == world)
        new = copy.create("Reload", item)
        self.assertEqual(Scene(copy, new).objects[0].z, 5)
        self.assertEqual(copy.export(new, "Clone", False)["generated_tiles"], 0)
        self.assertEqual(
            json.loads(next(self.root.glob("Worlds/*/Clone.world")).read_text())["cellData"],
            json.loads(world.read_text())["cellData"],
        )

    def test_stale_edit_and_native_overlap(self):
        studio = Studio(self.db)
        d = studio.create("linked", "linked:" + self.tile)
        stale = studio.read(d["id"])
        studio.save(d)
        with self.assertRaisesRegex(ValueError, "changed"):
            studio.save(stale)
        d["assets"].append(asdict(Asset(self.asset, 10, 10)))
        with self.assertRaisesRegex(ValueError, "linked tile"):
            studio.save(d)
        self.assertFalse((self.root / "Worlds").exists())

    def test_mod_parts_are_preview_only_and_detect_intersections(self):
        folder = self.root / "Mods/example"
        base = folder / "Objects/Database"
        base.mkdir(parents=True)
        mod, uid = str(uuid4()), str(uuid4())
        (folder / "description.json").write_text(
            json.dumps(dict(type="Blocks and Parts", name="Sample", localId=mod))
        )
        (base / "shapesets.shapedb").write_text(
            '{shapeSetList:["$CONTENT_DATA/Objects/Database/sample.json"]}'
        )
        (base / "sample.json").write_text(json.dumps(dict(blockList=[dict(uuid=uid, name="Sample block")])))
        studio = Studio(self.db)
        models = Models(studio.db)
        d = studio.create("test")
        key = "shape:" + mod + ":" + uid
        d["assets"] = [asdict(Asset(key, x, 0)) for x in [0, 0.1, 10]]
        studio.save(d)
        report = intersections(Scene(studio, d), models)
        self.assertEqual(len(report["pairs"]), 1)
        with self.assertRaisesRegex(ValueError, "reference"):
            studio.export(d, "sample", False)
        self.assertEqual(studio.export(d, "sample", omit_references=True)["omitted_references"], 3)

    def test_linked_tile_placement_and_missing_dependency(self):
        d = self.db.new("Native", "World")
        d["size"] = 4
        result = self.db.save_world(d, [Placement(self.tile, -1, 0, 1)])
        self.path.unlink()
        studio = Studio(self.db)
        draft = studio.create("Imported", "world:Worlds/" + result["id"] + "/Native.world")
        self.assertTrue(draft["missing"])
        with self.assertRaisesRegex(ValueError, "missing"):
            studio.export(draft, "copy")

    def test_reject_truncated_tile(self):
        self.path.write_bytes(self.path.read_bytes()[:80])
        with self.assertRaises(ValueError):
            read_tile(self.path)

    def test_water_cells_and_node_encoding(self):
        import struct

        from lz4.block import decompress

        from studio import water_rectangle
        from tile_format import WATER

        self.db.library[WATER] = dict(name="water", colors={})
        studio = Studio(self.db)
        d = studio.create("Canal")
        grid = [[2.0] * 33 for _ in range(33)]
        d["grids"] = [dict(x=0, y=0, grid=grid)]
        assets = list(water_rectangle(d, -8, 0, 72, 24, 3, 4))
        self.assertEqual([(a.x, a.y, a.z) for a in assets], [(-4, 12, 1), (32, 12, -1)])
        d["assets"] = [asdict(a) for a in assets]
        studio.save(d)
        self.assertEqual(studio.export(studio.read(d["id"]), "Channel", False)["generated_tiles"], 2)
        for path in self.root.glob("Tiles/*/*.tile"):
            if path == self.path:
                continue
            data = path.read_bytes()
            count, pos, packed, raw = struct.unpack_from("<4I", data, 60 + 164)
            self.assertEqual(count, 1)
            node = decompress(data[pos : pos + packed], raw)
            self.assertEqual(node[:7], b"\x01\x05WATER")
            self.assertEqual(node[47:], bytes([1, 0, 0, 0, 0, 0]))
            _, objects = read_tile(path)
            (a,) = objects
            np.testing.assert_allclose(
                struct.unpack_from("<10f", node, 7),
                [a.x, 12, 1, 2**-0.5, 0, 0, 2**-0.5, a.scale[0] / 4, 4, 24],
                atol=1e-6,
            )
        with self.assertRaises(ValueError):
            list(water_rectangle(d, 0, 0, 10, 10, 3, 0))
        assets[1].x = 33
        with self.assertRaisesRegex(ValueError, "boundaries"):
            compile_tile(str(uuid4()), assets[1:], self.db.library, grid)

    def test_clearance_contains_touches_rotations_and_missing_models(self):
        from types import SimpleNamespace

        from intersection import clearance

        class Boxes:
            def parts(self, key):
                pts = np.array([[x, y, z] for x in [-0.5, 0.5] for y in [-0.5, 0.5] for z in [-0.5, 0.5]])
                return [(pts, None, None)], "unknown" if key == "missing" else "model"

        scene = SimpleNamespace(
            objects=[
                Asset("road", 0, 0, 0, 45, (30, 0.1, 2)),
                Asset("bench", 3, 3, 0.6),
                Asset("bench", 3, -3, 0),
                Asset("metro", 0, 0, -3),
                Asset("missing", 0, 0),
                Asset("inside", 0, 0, 0),
            ]
        )
        result = clearance(scene, Boxes(), [1, 2, 3, 4, 5], [0])
        self.assertEqual(result["missing"], [4])
        self.assertEqual({p["a"] for p in result["pairs"]}, {1, 5})
        self.assertEqual(clearance(scene, Boxes(), [1], [0], vertical_gap=0)["pairs"], [])
        self.assertEqual(len(clearance(scene, Boxes(), [0, 5], [0, 5])["pairs"]), 1)
