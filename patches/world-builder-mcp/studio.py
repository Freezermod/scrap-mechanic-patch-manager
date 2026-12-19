"""Shared project store for the MCP and desktop viewer. No native writes until export."""

import json
import math
from collections import defaultdict
from copy import copy
from dataclasses import asdict, replace
from uuid import UUID, uuid4

import numpy as np

from landscape import landscape
from native_scene import (
    installed_tiles,
    native_world,
    native_world_data,
    read_tile,
    rotate,
)
from projects import add_grid, atomic_write, safe_name
from tile_format import WATER, Asset, Hill, Rise, asset_record, check_cell_size, surface_z, terrain
from workshop import parts
from world_format import Placement, compile_world


def load(path):
    return json.loads(path.read_text("utf-8-sig"))


def summary(d):
    return {k: d[k] for k in ("id", "name", "revision", "size", "missing")} | dict(
        assets=len(d["assets"]), tiles=len(d["tiles"]), imported_cells=len(d["cells"])
    )


def grids_for(d):
    grids = {(v["x"], v["y"]): v["grid"] for v in d["grids"]}
    rises = defaultdict(list)
    for row in d["rises"]:
        h = Rise(**row)
        if not 0 <= h.flat_radius < h.radius <= 64 * d["size"] or not -64 <= h.height <= 64:
            raise ValueError("Invalid rise")
        for x in range(-d["size"] // 2, d["size"] // 2):
            for y in range(-d["size"] // 2, d["size"] // 2):
                a, b = h.x - x * 64, h.y - y * 64
                if math.hypot(max(-a, 0, a - 64), max(-b, 0, b - 64)) < h.radius:
                    rises[x, y].append(replace(h, x=a, y=b))
    for key, hs in rises.items():
        g = terrain([], hs)
        grids[key] = add_grid(g, grids[key]) if key in grids else g
    return grids


def water_rectangle(d, x, y, width, length, surface, depth):
    """Split an absolute water level into editable cell-local volumes."""
    edge = d["size"] * 32
    if not (
        -edge <= x < x + width <= edge
        and -edge <= y < y + length <= edge
        and math.isfinite(surface)
        and 0 < depth <= 64
    ):
        raise ValueError("Water must fit the draft with positive dimensions and depth up to 64 m.")
    grids = grids_for(d)
    for i in range(math.floor(x / 64), math.ceil((x + width) / 64)):
        for j in range(math.floor(y / 64), math.ceil((y + length) / 64)):
            x0, x1 = max(x, i * 64), min(x + width, (i + 1) * 64)
            y0, y1 = max(y, j * 64), min(y + length, (j + 1) * 64)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            ground = surface_z(grids.get((i, j), FLAT), cx - i * 64, cy - j * 64)
            yield Asset(
                WATER,
                cx,
                cy,
                surface - depth / 2 - ground,
                scale=(4 * (x1 - x0), 4 * depth, 4 * (y1 - y0)),
                water=True,
            )


class Studio:
    def __init__(self, db):
        self.db = copy(db)
        references, self.pack_errors = parts(db.user)
        self.db.library = db.library | {key: v[0] for key, v in references.items()}
        self.folder = db.root / "studio"
        if self.folder.is_symlink():
            raise ValueError("Invalid studio folder")
        self.tiles = installed_tiles(db.game, db.user)
        self.sources = {}
        for kind in ("Worlds", "Mods"):
            for f in (db.user / kind).glob("*/*.world"):
                if f.is_symlink() or f.parent.is_symlink():
                    continue
                self.sources["world:" + kind + "/" + f.parent.name + "/" + f.name] = f
        for f in db.root.glob("*/project.json"):
            try:
                if not f.is_symlink() and not f.parent.is_symlink() and load(f)["kind"] == "World":
                    self.sources["recipe:" + str(UUID(f.parent.name))] = f
            except (ValueError, OSError, KeyError):
                pass

    def items(self):
        for key, path in self.sources.items():
            recipe = key.startswith("recipe:")
            yield dict(
                kind="MCP" if recipe else "World", id=key, name=load(path)["name"] if recipe else path.stem
            )
        for k, t in self.tiles.items():
            yield dict(kind="Tile", id=k, name=t["name"], source=t["source"], size=t["size"])
        for f in self.folder.glob("*.smworld"):
            try:
                yield dict(kind="Draft", **summary(self.read(f.stem)))
            except (ValueError, OSError, KeyError):
                pass

    def path(self, uid):
        path = self.folder / (str(UUID(uid)) + ".smworld")
        if path.is_symlink():
            raise ValueError("Invalid draft path")
        return path

    def read(self, uid, revision=None):
        d = load(self.path(uid))
        if d["format"] != 1 or d["id"] != uid:
            raise ValueError("Unknown draft format")
        if revision is not None and d["revision"] != revision:
            raise ValueError("Draft changed. Refresh before editing.")
        return d

    def create(self, name, source="", size=16, extract=False):
        d = dict(
            format=1,
            id=str(uuid4()),
            name=safe_name(name),
            size=size,
            revision=0,
            assets=[],
            tiles=[],
            grids=[],
            rises=[],
            cells=[],
            missing=[],
            native_base=None,
        )
        if extract and source not in self.tiles:
            raise ValueError("Extraction requires a tile ID")
        if source in self.tiles:
            n = self.tiles[source]["size"]
            d["size"] = max(size, n)
            d["tiles"] = [asdict(Placement(source, -(n // 2), -(n // 2)))]
        elif source in self.sources and source.startswith("world:"):
            d["size"], d["cells"], d["missing"], d["native_base"] = native_world(
                self.sources[source], self.tiles
            )
        elif source in self.sources:
            world = load(self.sources[source])
            d["size"] = world["size"]
            d["native_base"] = world.get("native_base")
            if d["native_base"]:
                _, d["cells"], d["missing"], _ = native_world_data(d["native_base"], self.tiles)
            for row in world["placements"]:
                p = Placement(**row)
                if p.tile_id.startswith(("stock:", "linked:")):
                    d["tiles"].append(row)
                    continue
                tile = load(self.db.root / str(UUID(p.tile_id)) / "project.json")
                g = terrain([Hill(**v) for v in tile["hills"]], [Rise(**v) for v in tile.get("rises", [])])
                if "base_grid" in tile:
                    g = add_grid(g, tile["base_grid"])
                if np.any(g):
                    d["grids"].append(dict(x=p.x, y=p.y, grid=np.rot90(g, -p.rotation).tolist()))
                for obj in tile["assets"]:
                    a = Asset(**obj)
                    x, y = rotate(a.x, a.y, 64, p.rotation)
                    d["assets"].append(
                        asdict(replace(a, x=p.x * 64 + x, y=p.y * 64 + y, yaw=a.yaw + 90 * p.rotation))
                    )
        elif source:
            raise ValueError("Unknown source. Search the studio library first.")
        if extract:
            scene = Scene(self, d)
            if scene.warnings:
                raise ValueError(scene.warnings[0])
            d["tiles"] = []
            d["grids"] = [dict(x=x, y=y, grid=grid.tolist()) for (x, y), grid in scene.grids.items()]
            for a in scene.objects:
                grid = scene.grids.get((math.floor(a.x / 64), math.floor(a.y / 64)), FLAT)
                height = surface_z(grid, a.x % 64, a.y % 64)
                d["assets"].append(asdict(replace(a, z=float(a.z - height))))
        return self.save(d)

    def save(self, d):
        if d["size"] not in (4, 8, 16, 20, 32):
            raise ValueError("Choose 4, 8, 16, 20 or 32 cells.")
        if len(d["rises"]) > 128:
            raise ValueError("Use at most 128 terrain rises.")
        if d["revision"]:
            self.read(d["id"], d["revision"])
        missing = {p["tile_id"] for p in d["tiles"]} - self.tiles.keys()
        if missing:
            raise ValueError(f"Missing tile {next(iter(missing))}")
        layout = compile_world(d["size"], [Placement(**p) for p in d["tiles"]], self.tiles)
        occupied = {(p["x"], p["y"]) for p in layout["cellData"] if p["path"]}
        base = {(c["x"], c["y"]) for c in (d["native_base"] or {}).get("cellData", []) if c["path"]}
        if occupied & base:
            raise ValueError("A tile overlaps the imported world.")
        grids = grids_for(d)
        generated = set(grids)
        usage = defaultdict(lambda: (0, 0))
        for row in d["assets"]:
            a = Asset(**row)
            x, y = math.floor(a.x / 64), math.floor(a.y / 64)
            if not (-d["size"] // 2 <= x < d["size"] // 2 and -d["size"] // 2 <= y < d["size"] // 2):
                raise ValueError("Object outside world")
            local = replace(a, x=a.x - 64 * x, y=a.y - 64 * y)
            if a.asset_id.startswith("shape:"):
                if a.asset_id not in self.db.library:
                    raise ValueError("Unknown Workshop part")
                entry = self.db.library[a.asset_id]
                asset_record(replace(local, asset_id=entry["shape_id"]), {entry["shape_id"]: entry}, FLAT)
            else:
                generated.add((x, y))
                record = asset_record(local, self.db.library, grids.get((x, y), FLAT))
                count, size = usage[x, y]
                usage[x, y] = count + 1, size + len(record)
                try:
                    check_cell_size(*usage[x, y])
                except ValueError as exc:
                    raise ValueError(f"Cell ({x}, {y}) — {exc}") from exc
        if conflict := generated & (base | occupied):
            raise ValueError(f"Cell {min(conflict)} contains a linked tile. Move the object or tile first.")
        self.folder.mkdir(parents=True, exist_ok=True)
        d["revision"] += 1
        # Compact JSON avoids building millions of indentation fragments for large drafts.
        atomic_write(self.path(d["id"]), json.dumps(d, separators=(",", ":"), allow_nan=False).encode())
        return d

    def export(self, d, name, dry=True, omit_references=False):
        refs = sum(a["asset_id"].startswith("shape:") for a in d["assets"])
        if refs and not omit_references:
            raise ValueError(
                f"{refs} mod blocks or parts are preview references. Remove them or explicitly omit references before terrain export."
            )
        if d["native_base"]:
            _, _, missing, _ = native_world_data(d["native_base"], self.tiles)
            if missing:
                raise ValueError("Restore missing tile dependencies and reopen before exporting.")
        if d["missing"]:
            raise ValueError("Restore missing tile dependencies before exporting.")
        db = copy(self.db)
        db.stock = self.tiles
        return landscape(
            db,
            name,
            d["size"],
            [Asset(**a) for a in d["assets"] if not a["asset_id"].startswith("shape:")],
            [Rise(**r) for r in d["rises"]],
            [Placement(**p) for p in d["tiles"]],
            dry,
            grids={(v["x"], v["y"]): v["grid"] for v in d["grids"]},
            native_base=d["native_base"],
        ) | {"omitted_references": refs}


FLAT = [[0.0] * 33 for _ in range(33)]


class Scene:
    def __init__(self, studio, d):
        self.db = studio.db
        self.size = d["size"]
        self.grids = grids_for(d)
        self.objects = [None] * len(d["assets"])
        self.warnings = list(d["missing"])
        self.editable = len(d["assets"])
        cells = defaultdict(list)
        for c in d["cells"]:
            cells[c["tile_id"]].append(c)
        for row in d["tiles"]:
            p = Placement(**row)
            if p.tile_id not in studio.tiles:
                self.warnings.append(p.tile_id)
                continue
            n = studio.tiles[p.tile_id]["size"]
            for i in range(n):
                for j in range(n):
                    x, y = rotate(i, j, n - 1, p.rotation)
                    cells[p.tile_id].append(
                        dict(x=p.x + x, y=p.y + y, rotation=p.rotation, offsetX=i, offsetY=j)
                    )
        for key, rows in cells.items():
            try:
                grids, assets = read_tile(studio.tiles[key]["file"])
                groups = defaultdict(list)
                for a in assets:
                    # Cell membership comes from the directory, even for overhanging pivots.
                    groups[a.cell].append(a)
                for c in rows:
                    x, y, r = c["x"], c["y"], c["rotation"]
                    offset = c["offsetX"], c["offsetY"]
                    self.grids[x, y] = np.rot90(grids[offset], -r)
                    for a in groups[offset]:
                        u, v = rotate(a.x - offset[0] * 64, a.y - offset[1] * 64, 64, r)
                        self.objects.append(replace(a, x=x * 64 + u, y=y * 64 + v, yaw=a.yaw + 90 * r))
            except (OSError, ValueError, KeyError) as exc:
                self.warnings.append(f"{key} {exc}")

        for i, obj in enumerate(d["assets"]):
            a = Asset(**obj)
            grid = self.grids.get((math.floor(a.x / 64), math.floor(a.y / 64)), FLAT)
            self.objects[i] = replace(a, z=a.z + surface_z(grid, a.x % 64, a.y % 64))
