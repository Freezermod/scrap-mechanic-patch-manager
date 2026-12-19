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

    def test_nested_collections_survive_copy_delete_and_export(self):
        from studio import assign_group, group_counts, members, remove_objects, transform_group

        studio = Studio(self.db)
        d = studio.create("Grouped", size=4)
        d["assets"] = [asdict(Asset(self.asset, x, 4, 3)) for x in (3, 5, 7)]
        assign_group(d, [1], "Rail/Seats")
        assign_group(d, [2], "Rail/Lights")
        studio.save(d)
        d = studio.read(d["id"])
        self.assertEqual(group_counts(d)["Rail"], 2)
        transform_group(d, "Rail", dx=10, yaw=90, destination="Copy", duplicate=True)
        self.assertEqual(members(d, "Copy"), {3, 4})
        self.assertEqual(d["assets"][3]["x"], 16)
        self.assertEqual(d["assets"][3]["y"], 3)
        self.assertEqual(d["assets"][3]["yaw"], 90)
        remove_objects(d, {0, 1})
        self.assertEqual(members(d, "Copy/Seats"), {1})
        transform_group(d, "Copy", destination="Station/West")
        self.assertEqual(members(d, "Station"), {1, 2})
        assign_group(d, [2], "")
        self.assertEqual(members(d, "Station"), {1})
        self.assertEqual(studio.export(studio.save(d), "Native", True)["assets"], 3)

    def test_collection_move_preserves_world_height(self):
        from studio import assign_group, transform_group

        studio = Studio(self.db)
        d = studio.create("Slopes", size=4)
        d["assets"] = [asdict(Asset(self.asset, 4, 6, 3))]
        d["grids"] = [dict(x=1, y=0, grid=[[5.0] * 33 for _ in range(33)])]
        assign_group(d, [0], "Light")
        transform_group(d, "Light", dx=64, dz=2)
        self.assertEqual(d["assets"][0]["z"], 0)
        self.assertEqual(Scene(studio, d).objects[0].z, 5)
        with self.assertRaises(ValueError):
            transform_group(d, "Light", destination="Light/Copy", duplicate=True)
        with self.assertRaises(ValueError):
            assign_group(d, [0], "Light//Invalid")
        d["groups"]["Duplicate"] = [0]
        with self.assertRaises(ValueError):
            studio.save(d)

    def test_history_keeps_revision_and_branches(self):
        studio = Studio(self.db)
        d = studio.create("Steps")
        d["assets"].append(asdict(Asset(self.asset, 1, 2)))
        studio.save(d)
        undo = studio.restore(d["id"], d["revision"])
        self.assertEqual(undo["assets"], [])
        self.assertGreater(undo["revision"], d["revision"])
        with self.assertRaises(ValueError):
            studio.save(d)
        redo = studio.restore(undo["id"], undo["revision"], True)
        self.assertEqual(len(redo["assets"]), 1)
        undo = studio.restore(redo["id"], redo["revision"])
        studio.save(undo)
        with self.assertRaises(ValueError):
            studio.restore(undo["id"], undo["revision"], True)

    def test_linked_collection_and_unlink(self):
        from studio import (
            assign_group,
            instance_group,
            members,
            remove_objects,
            transform_group,
            unlink_group,
        )

        studio = Studio(self.db)
        d = studio.create("Linked")
        d["assets"] = [asdict(Asset(self.asset, 1, 4, 2))]
        assign_group(d, [0], "Source/Light")
        instance_group(d, "Source", "West", dx=10)
        studio.save(d)
        self.assertEqual(members(d, "West/Light"), {1})
        self.assertEqual(d["assets"][1]["x"], 11)
        with self.assertRaises(ValueError):
            remove_objects(d, {1})
        with self.assertRaises(ValueError):
            instance_group(d, "West", "Loop")
        d["assets"][0]["z"] = 16
        transform_group(d, "West", dx=5)
        studio.save(d)
        self.assertEqual(d["assets"][1]["z"], 16)
        self.assertEqual(d["assets"][1]["x"], 16)
        self.assertEqual(studio.export(d, "Copy", True)["assets"], 2)
        unlink_group(d, "West")
        d["assets"][0]["z"] = 3
        studio.save(d)
        self.assertEqual(d["assets"][1]["z"], 16)

    def test_tall_asset_height_round_trip(self):
        tower = Asset(self.asset, 24, 31, 443.25)
        self.path.write_bytes(compile_tile(str(uuid4()), [tower], self.db.library, terrain([])))
        _, rows = read_tile(self.path)
        self.assertAlmostEqual(rows[0].z, tower.z)
        tower.z = 513
        with self.assertRaises(ValueError):
            compile_tile(str(uuid4()), [tower], self.db.library, terrain([]))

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
        from intersection import collection_clearance

        d = {"groups": {"Roads": [0], "Props": [1, 3, 5]}}
        scene.objects[0].colors = {"road": "123456"}
        hits = collection_clearance(
            d, scene, Boxes(), "Props", "Roads", "123456", vertical_gap=4, above_only=True
        )
        self.assertEqual({p["a"] for p in hits["pairs"]}, {1, 5})
        scene.objects.append(Asset("overlap", 0, 0, -0.45))
        tops = clearance(scene, Boxes(), [5, 6], [0], matching_tops=True)
        self.assertEqual([p["a"] for p in tops["pairs"]], [6])
        result = clearance(scene, Boxes(), [1, 2, 3, 4, 5], [0])
        self.assertEqual(result["missing"], [4])
        self.assertEqual({p["a"] for p in result["pairs"]}, {1, 5})
        self.assertEqual(clearance(scene, Boxes(), [1], [0], vertical_gap=0)["pairs"], [])
        self.assertEqual(len(clearance(scene, Boxes(), [0, 5], [0, 5])["pairs"]), 1)

    def test_dense_draft_and_large_native_group(self):
        from studio_tools import register
        from tile_format import MAX_ASSET_BYTES, MAX_CELL_ASSETS, check_cell_size

        studio = Studio(self.db)
        d = studio.create("City")
        obj = Asset(self.asset, -1, 0)
        d["assets"] = [asdict(obj)] * 32769
        studio.save(d)
        loaded = studio.read(d["id"])
        with self.assertRaisesRegex(ValueError, r"Cell \(-1, 0\).*compatibility limit"):
            studio.export(loaded, "City export", False)
        self.assertFalse((self.root / "Worlds").exists())
        for i, row in enumerate(loaded["assets"]):
            row["x"] += (i % 3) * 64
        result = studio.export(loaded, "City export")
        self.assertEqual(result["assets"], 32769)
        self.assertEqual(result["dense_cells"], [{"x": i, "y": 0, "assets": 10923} for i in (-1, 0, 1)])
        tools = {}
        register(lambda f: tools.setdefault(f.__name__, f), self.db, None)
        page = tools["studio_inspect"](d["id"], offset=32768, limit=2)
        self.assertEqual(page["total"], 32769)
        self.assertEqual([row["index"] for row in page["objects"]], [32768])

        data = compile_tile(str(uuid4()), [Asset(self.asset, 63, 0)] * 17000, self.db.library, terrain([]))
        path = self.root / "dense.tile"
        path.write_bytes(data)
        self.assertEqual(len(read_tile(path)[1]), 17000)
        check_cell_size(MAX_CELL_ASSETS, MAX_ASSET_BYTES)
        for count, size in [(MAX_CELL_ASSETS + 1, 0), (1, MAX_ASSET_BYTES + 1)]:
            with self.assertRaisesRegex(ValueError, "cell budget"):
                check_cell_size(count, size)

    def test_all_world_cells_can_be_generated(self):
        studio = Studio(self.db)
        d = studio.create("Full", size=32)
        d["assets"] = [
            asdict(Asset(self.asset, x * 64, y * 64)) for x in range(-16, 16) for y in range(-16, 16)
        ]
        studio.save(d)
        result = studio.export(d, "Full export")
        self.assertEqual(result["generated_tiles"], 1024)
        self.assertEqual(result["dense_cells"], [])

    def test_million_asset_cell_round_trip(self):
        """Opt in with SM_STUDIO_STRESS=1. Requires several GiB of free RAM."""
        import os

        if os.getenv("SM_STUDIO_STRESS") != "1":
            self.skipTest("set SM_STUDIO_STRESS=1 for the million-object native export")

        studio = Studio(self.db)
        d = studio.create("Million")
        template = asdict(Asset(self.asset, 0, 0))
        d["assets"] = [
            dict(template, x=(i % 1024 + 0.5) / 16, y=(i // 1024 + 0.5) / 16) for i in range(1_048_576)
        ]
        studio.save(d)
        d["assets"].clear()
        d = studio.read(d["id"])
        self.assertEqual(len(d["assets"]), 1_048_576)
        with self.assertRaisesRegex(ValueError, "compatibility limit"):
            studio.export(d, "Million export")
        for i, row in enumerate(d["assets"]):
            row["x"] += (i % 8 - 4) * 64
            row["y"] += ((i // 8) % 8 - 4) * 64
        result = studio.export(d, "Million export", False)
        self.assertEqual((result["generated_tiles"], result["busiest_cell"]), (64, 16384))
        count = 0
        for placement in self.db.read(result["id"])["placements"]:
            path = next((self.root / "Tiles" / placement["tile_id"]).glob("*.tile"))
            count += len(read_tile(path)[1])
        self.assertEqual(count, 1_048_576)

    def test_native_export_count_and_byte_guards(self):
        from tile_format import MAX_EXPORT_ASSETS, MAX_EXPORT_BYTES, check_export_size

        check_export_size(MAX_EXPORT_ASSETS, MAX_EXPORT_BYTES)
        for count, size in [(MAX_EXPORT_ASSETS + 1, 0), (1, MAX_EXPORT_BYTES + 1)]:
            with self.assertRaisesRegex(ValueError, "compatibility limit"):
                check_export_size(count, size)
        # Each oak has a paint slot, so the byte limit is reached first.
        with self.assertRaisesRegex(ValueError, "compatibility limit"):
            compile_tile(
                str(uuid4()), [Asset(self.asset, 1, 2)] * MAX_EXPORT_ASSETS, self.db.library, terrain([])
            )
