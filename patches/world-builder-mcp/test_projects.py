"""Run with uv run python -m unittest in this directory. No game files required."""

import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from lz4.block import decompress
from PIL import Image

from landscape import LEFT, RIGHT, STRAIGHT, landscape, rail_joins, rail_route
from projects import Projects
from tile_format import Asset, Hill, Rise
from world_builder_mcp import configure
from world_format import Placement, measure, transformed


class EditorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        database = self.root / "Data/Terrain/Database"
        database.mkdir(parents=True)
        index = {"assetSetList": [{"assetSet": "$GAME_DATA/Terrain/Database/test.json"}]}
        (database / "assetsets.json").write_text(json.dumps(index))
        self.asset = str(uuid4())
        data = {
            "assetListRenderable": [
                {"uuid": self.asset, "name": "oak", "defaultColors": {"leaves": ["abcdef"]}}
            ]
        }
        (database / "test.json").write_text("// test\n" + json.dumps(data))
        stock = database.parent / "Tiles/CreativeTiles"
        stock.mkdir(parents=True)
        (stock / "test.tile").write_bytes(struct.pack("<4s28xII", b"TILE", 2, 2))
        configure(self.root, self.root, "enable")
        self.db = Projects(self.root, self.root)
        self.tile = self.db.save_tile(
            self.db.new("Oak Hill", "Tile"),
            [Asset(self.asset, 32, 32, colors={"leaves": "#ff8844"})],
            [Hill(32, 32, 12, 5)],
        )["id"]
        self.path = self.root / "Tiles" / self.tile / "Oak Hill.tile"

    def test_native_tile(self):
        b = self.path.read_bytes()
        self.assertEqual(b, self.path.with_suffix(".tile.export").read_bytes())
        self.assertEqual(struct.unpack_from("<4sI", b), (b"TILE", 13))
        self.assertEqual(struct.unpack_from("<7I", b, 32), (1, 1, 60, 388, 448, len(b) - 448, 0))
        for i in range(6):
            offset, size, raw = struct.unpack_from("<I20xI20xI", b, 60 + i * 4)
            block = decompress(b[offset : offset + size], uncompressed_size=raw)
            self.assertEqual(len(block), 8 * (((32 >> i) + 1) ** 2 + ((64 >> i) + 1) ** 2))
        count, offset, size, raw = struct.unpack_from("<I12xI12xI12xI", b, 152)
        self.assertEqual(count, 1)
        record = decompress(b[offset : offset + size], uncompressed_size=raw)
        self.assertEqual(struct.unpack_from("<3f", record), (32, 32, 5))
        self.assertEqual(struct.unpack_from("<3f", record, 28), (0.25, 0.25, 0.25))
        self.assertEqual(record[40:56], UUID(self.asset).bytes)
        self.assertEqual(record[56:], b"\x01\x06leaves\xff\x88\x44\xff\0")

    def test_installed_pack_and_cross_tile_preview(self):
        pack = self.root / "Mods" / "Rails"
        database = pack / "Terrain/Database"
        database.mkdir(parents=True)
        mod = {"name": "Rails", "fileId": 125, "localId": str(uuid4())}
        (pack / "description.json").write_text(json.dumps(dict(mod, type="Terrain Assets")))
        index = {
            "assetSetList": [
                {"assetSet": "$MOD_DATA/../outside.json"},
                {"assetSet": "$CONTENT_DATA/Terrain/Database/test.assetset", "categories": ["Tracks"]},
            ]
        }
        (database / "assetsets.assetdb").write_text(json.dumps(index))
        outside = str(uuid4())
        (pack.parent / "outside.json").write_text(
            json.dumps({"assetListRenderable": [{"uuid": outside, "name": "outside"}]})
        )
        rail = str(uuid4())
        rows = [
            {"uuid": self.asset, "name": "duplicate"},
            {"uuid": rail, "name": "straight", "col": "$MOD_DATA/rail.obj"},
        ]
        (database / "test.assetset").write_text(json.dumps({"assetListRenderable": rows}))
        (pack / "rail.obj").write_text("v 0 0 0\nv 24 0 0\nv 0 0 -24\nf 1 2 3\n")
        db = Projects(self.root, self.root)
        self.assertNotIn(outside, db.library)
        self.assertEqual(db.library[self.asset]["name"], "oak")
        self.assertEqual(db.library[rail]["categories"], ["Rails", "Tracks"])
        db.edit_tile(self.tile, 1, [Asset(rail, 63, 32), Asset(rail, 42, 32)], [], None)
        info = self.path.parent / "description.json"
        self.assertEqual(json.loads(info.read_bytes())["dependencies"], [mod])
        with Image.open(db.root / self.tile / "overhang.png") as layer:
            self.assertEqual(layer.getpixel((648, 376))[3], 255)
            self.assertEqual(layer.getpixel((636, 376))[3], 0)
        world = db.new("Rail loop", "World")
        world["size"] = 4
        db.save_world(world, [Placement(self.tile, 0, 0, 1)])
        page = (db.root / world["id"] / "preview.html").read_text()
        self.assertIn(f'rotate(-90deg)" src="../{self.tile}/overhang.png"', page)
        db.edit_tile(self.tile, 2, [], [1, 2], None)
        self.assertIsNone(json.loads(info.read_bytes())["dependencies"])

    def test_rail_pivots_and_closure(self):
        library = {STRAIGHT, LEFT, RIGHT}
        route = rail_route(library, 4, -2, 0, [32, "left", "left"] * 4, True, {})
        self.assertLess(route["gap_m"], 1e-9)
        self.assertEqual(route["heading_error_deg"], 0)
        self.assertIsNone(route["max_join_gap_m"])
        previous = (4, -2, 0)
        for row in route["assets"]:
            a = Asset(**row)
            end = {STRAIGHT: (1.625, 0, -16), LEFT: (-21.125, 0, -54.125)}[a.asset_id]
            start, finish = transformed(a, [(1.625, 0, 0), end])
            for left, right in zip(previous, start):
                self.assertAlmostEqual(left, right)
            previous = finish
        with self.assertRaisesRegex(ValueError, "misses"):
            rail_route(library, 0, 0, 45, [1, "right"], True, {})
        with self.assertRaisesRegex(ValueError, "Install"):
            rail_route({}, 0, 0, 0, [16], False, {})
        obj = self.root / "line.obj"
        obj.write_text(
            "".join(f"v {x} 1.905 {z}\n" for x in [2.3, 2.7, 10.3, 10.7] for z in [0, -64]) + "f 1 2 3\n"
        )
        data = rail_route(library, 4, 3, 37, [32], False, {STRAIGHT: obj})
        self.assertLess(data["max_join_gap_m"], 1e-8)
        data["assets"][1]["x"] += 0.3
        self.assertGreater(rail_joins(data["assets"], {STRAIGHT: obj}, False), 0.29)

    def test_landscape_shared_heights_and_local_edit(self):
        args = (
            self.db,
            "Vale",
            4,
            [Asset(self.asset, -0.5, 5), Asset(self.asset, 0, 5)],
            [Rise(0, 3, 27, 4, 8)],
            [],
        )
        before = self.db.projects()
        result = landscape(*args, True)
        self.assertEqual(self.db.projects(), before)
        self.assertEqual(result["generated_tiles"], 4)
        world = self.db.read(landscape(*args, False)["id"])
        tiles = {(p["x"], p["y"]): self.db.read(p["tile_id"]) for p in world["placements"]}
        left, right = tiles[-1, 0], tiles[0, 0]
        self.assertEqual(left["assets"][0]["x"], 63.5)
        self.assertEqual(right["assets"][0]["x"], 0)
        self.db.edit_tile(right["id"], 1, [], [], [Hill(16, 16, 10, 2)])

        def heights(tile, level):
            data = (self.db.folder(tile) / (tile["name"] + ".tile")).read_bytes()
            offset, n, raw = struct.unpack_from("<I20xI20xI", data, 60 + 4 * level)
            grid = decompress(data[offset : offset + n], uncompressed_size=raw)
            side = 1 + (32 >> level)
            return [
                [struct.unpack_from("<f", grid, (x + y * side) * 8)[0] for x in range(side)]
                for y in range(side)
            ]

        for level in range(6):
            self.assertEqual(
                [row[-1] for row in heights(left, level)], [row[0] for row in heights(right, level)]
            )
        self.assertEqual(heights(right, 0)[0][0], 4)
        page = self.db.root / world["id"] / "preview.html"
        page.write_text("old preview")
        self.db.refresh_preview(world["id"])
        self.assertIn("#detail", page.read_text())
        self.assertEqual(self.db.read(world["id"]), world)
        self.assertEqual(self.db.read(right["id"])["revision"], 2)
        with self.assertRaisesRegex(ValueError, "already exists"):
            landscape(*args, False)

    def test_landscape_invalid_or_failed_batch(self):
        before = self.db.projects()
        args = (self.db, "Batch", 4, [Asset(self.asset, -1, 0), Asset(self.asset, 0, 0)])
        with self.assertRaisesRegex(ValueError, "overlap"):
            landscape(*args, [], [Placement("stock:test", -1, 0)], False)
        with self.assertRaisesRegex(ValueError, "flat_radius"):
            landscape(*args, [Rise(1, 1, 10, 2, 10)], [], False)
        with self.assertRaisesRegex(ValueError, "indices"):
            landscape(*args, [], [], True, [2])
        original = Path.rename

        def fail(path, target):
            if target.parent == self.root / "Worlds":
                raise OSError("simulated failure")
            return original(path, target)

        with patch.object(Path, "rename", fail), self.assertRaisesRegex(OSError, "simulated"):
            landscape(*args, [], [], False)
        self.assertEqual(self.db.projects(), before)
        self.assertEqual(list((self.root / "Tiles").iterdir()), [self.path.parent])

    def test_mesh_measurement_slope_fit_and_large_overhang(self):
        path = self.root / "slab.obj"
        path.write_text("v 0 0 0\nv 8 0 0\nv 0 4 -120\nf 1 2 3\n")
        a = Asset(self.asset, 32, 12, 3, yaw=90, scale=(2, 1, 1))
        self.assertIsNone(measure([a], self.db.library, {})[0]["bounds"])
        self.db.meshes[self.asset] = path
        bounds = measure([a], self.db.library, self.db.meshes)[0]["bounds"]
        self.assertEqual(bounds, {"min": [2, 12, 3], "max": [32, 16, 4]})
        self.db.edit_tile(self.tile, 1, [Asset(self.asset, 32, 62)], [0], [])
        with Image.open(self.db.root / self.tile / "overhang.png") as layer:
            self.assertEqual(layer.width, 1536)
            self.assertEqual(layer.getpixel((769, 352))[3], 255)
        result = landscape(self.db, "Trail", 4, [a], [Rise(30, 15, 32, 3)], [], False, [0])
        world = self.db.read(result["id"])
        pieces = [self.db.read(p["tile_id"]) for p in world["placements"]]
        fitted = next(p["assets"][0] for p in pieces if p["assets"])
        self.assertLess(fitted["pitch"], -1)
        self.db.library[STRAIGHT] = self.db.library[self.asset]
        self.db.meshes[STRAIGHT] = path
        result = landscape(self.db, "Hilly", 4, [Asset(STRAIGHT, 5, 5)], [Rise(5, 5, 18, 3)], [], True)
        self.assertEqual(result["rails_on_uneven_ground"], [0])

    def test_world(self):
        p = self.db.new("Hills", "World")
        p["size"] = 4
        self.db.save_world(p, [Placement("stock:test", -2, -2, 1), Placement(self.tile, 0, 0, 3)])
        folder = self.db.folder(p)
        path = folder / "Hills.world"
        content = json.loads(path.read_bytes())
        self.assertEqual(len(content["cornerData"]), 25)
        self.assertEqual(len(content["cellData"]), 16)
        self.assertEqual(content["cellData"][0]["offsetY"], 1)
        self.assertEqual(content["cellData"][1]["offsetY"], 0)
        self.assertEqual(content["cellData"][4]["offsetX"], 1)
        self.assertEqual(content["cellData"][10]["path"], f"$CONTENT_{self.tile}/Oak Hill.tile")
        self.assertEqual(content["dependencies"][0]["contentId"], self.tile)
        self.assertEqual(
            json.loads((folder / "description.json").read_bytes())["dependencies"][0]["localId"], self.tile
        )
        for change in (Placement(self.tile, -1, -1), Placement(self.tile, 2, 0), Placement(self.tile, 1, 0, 4)):
            with self.assertRaises(ValueError):
                self.db.save_world(self.db.read(p["id"]), [change])
            self.assertEqual(json.loads(path.read_bytes()), content)
        self.db.save_world(self.db.read(p["id"]), [Placement("", 0, 0)])
        self.assertEqual(json.loads(path.read_bytes())["dependencies"], [])

    def test_stale_and_external_edits(self):
        old = self.path.read_bytes()
        self.db.edit_tile(self.tile, 1, [], [0], [])
        self.assertEqual(self.path.read_bytes()[8:24], old[8:24])
        with self.assertRaisesRegex(ValueError, "updated"):
            self.db.edit_tile(self.tile, 1, [], [], [])
        self.path.write_bytes(b"saved by editor")
        with self.assertRaisesRegex(ValueError, "outside"):
            self.db.edit_tile(self.tile, 2, [], [], [])
        configure(self.root, self.root, "disable")
        self.assertFalse(configure(self.root, self.root, "status")["enabled"])
        self.assertEqual(self.path.read_bytes(), b"saved by editor")

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            self.db.new("../test", "World")
        for asset in (
            Asset(self.asset, -1, 0),
            Asset("bad", 0, 0),
            Asset(self.asset, 1, 1, yaw=float("nan")),
            Asset(self.asset, 0, 0, colors={"leaves": "bad"}),
            Asset(self.asset, 1, 1, scale=(0, 1, 1)),
        ):
            with self.assertRaises(ValueError):
                self.db.edit_tile(self.tile, 1, [asset], [], None)
        self.assertEqual(self.db.read(self.tile)["revision"], 1)

    def test_failed_write_rolls_back(self):
        from projects import atomic_write

        calls = 0

        def fail_once(path, data):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise OSError("write failed")
            atomic_write(path, data)

        with patch("projects.atomic_write", fail_once), self.assertRaises(OSError):
            self.db.edit_tile(self.tile, 1, [], [0], None)
        self.assertEqual(self.db.read(self.tile)["revision"], 1)


if __name__ == "__main__":
    unittest.main()
