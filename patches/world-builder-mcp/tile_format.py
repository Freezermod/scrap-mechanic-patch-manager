"""Scrap Mechanic 0.7.3 Tile Editor format for a single 64 m terrain cell."""

import json
import math
import re
import struct
from dataclasses import dataclass, field
from uuid import UUID

from lz4.block import compress

# Studio resource guards. The native v13 counts are unsigned 32-bit values.
MAX_CELL_ASSETS = 1_048_576
MAX_ASSET_BYTES = 192 * 1024**2
DENSE_CELL = 10_000
# Conservative World Builder envelope from 0.7.3.776 load/save tests.
# 18,000 rocks (67 bytes each) loaded cleanly. 20,000 lost assets.
MAX_EXPORT_ASSETS = 18_000
MAX_EXPORT_BYTES = 1_206_000
WATER = "990cce84-a683-4ea6-83cc-d0aee5e71e15"


@dataclass
class Asset:
    asset_id: str
    x: float
    y: float
    z: float = 0
    yaw: float = 0
    scale: tuple[float, float, float] = (1, 1, 1)
    colors: dict[str, str] = field(default_factory=dict)
    pitch: float = 0
    roll: float = 0
    water: bool = False


@dataclass
class Hill:
    x: float
    y: float
    radius: float
    height: float


@dataclass
class Rise(Hill):
    """Radial terrain across cell boundaries. Coordinates may be outside a tile."""

    flat_radius: float = 0

    def elevation(self, x, y):
        t = (math.hypot(x - self.x, y - self.y) - self.flat_radius) / (self.radius - self.flat_radius)
        t = max(0, min(1, t))
        return self.height * (1 - t) ** 2 * (1 + 2 * t)


def rgba(value):
    value = value.removeprefix("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", value):
        raise ValueError("Paint must use RRGGBB or RRGGBBAA hex.")
    return value.lower() + ("ff" if len(value) == 6 else "")


def default_color(value):
    # Stock oak04 has an extra trailing "s", parking has a blank slot.
    color = value[0] if isinstance(value, list) else value
    return rgba(color.rstrip("s").strip() or "ffffff")


def asset_library(game, models=None):
    roots = {"$GAME_DATA": game / "Data", "$SURVIVAL_DATA": game / "Survival"}
    assets = {}
    for root in roots.values():
        index = root / "Terrain/Database/assetsets.json"
        if not index.is_file():
            continue
        for entry in json.loads(index.read_text("utf-8-sig"))["assetSetList"]:
            if entry.get("hidden"):
                continue
            key, relative = entry["assetSet"].split("/", 1)
            path = roots[key] / relative
            # Building.json contains whole-line comments.
            data = re.sub(r"(?m)^[ \t]*//.*$", "", path.read_text("utf-8-sig"))
            for item in json.loads(data)["assetListRenderable"]:
                if item.get("hidden"):
                    continue
                colors = {k: default_color(v) for k, v in item.get("defaultColors", {}).items()}
                uid = str(UUID(item["uuid"]))
                if models is not None:
                    models[uid] = (item, None)
                assets[uid] = {
                    "asset_id": uid,
                    "name": item["name"],
                    "categories": entry.get("categories", []),
                    "colors": colors,
                    "collision": bool(item.get("col")),
                }
    if not assets:
        raise ValueError("No terrain assets found. Check the game installation path.")
    return assets


def mod_path(folder, reference):
    key, relative = reference.replace("\\", "/").split("/", 1)
    path = (folder / relative).resolve()
    if key not in ("$MOD_DATA", "$CONTENT_DATA") or not path.is_relative_to(folder):
        raise ValueError("Expected a file inside the asset pack.")
    return path


def workshop_assets(user, library, models=None):
    """Index installed terrain packs. Never let a mod shadow a stock UUID."""
    meshes = {}
    for description in sorted((user / "Mods").glob("*/description.json")):
        folder = description.parent
        if folder.is_symlink() or description.is_symlink():
            continue
        try:
            info = json.loads(description.read_text("utf-8-sig"))
            if info["type"] != "Terrain Assets":
                continue
            mod = {
                "localId": str(UUID(info["localId"])),
                "name": str(info["name"]),
                "fileId": int(info.get("fileId") or 0),
            }
            folder = folder.resolve()
            for relative in ("Terrain/Database/assetsets.assetdb", "Database/assetsets.json"):
                index = mod_path(folder, "$MOD_DATA/" + relative)
                if index.is_file():
                    break
            entries = json.loads(index.read_text("utf-8-sig"))["assetSetList"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if not isinstance(entries, list):
            continue
        for entry in entries:
            try:
                path = mod_path(folder, entry["assetSet"])
                if path.suffix.lower() not in (".json", ".assetset") or entry.get("hidden"):
                    continue
                rows = json.loads(path.read_text("utf-8-sig"))["assetListRenderable"]
                categories = entry.get("categories") or [entry.get("category", "")]
                if not isinstance(rows, list) or not isinstance(categories, list):
                    continue
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            for item in rows:
                try:
                    uid = str(UUID(item["uuid"]))
                    if uid in library or item.get("hidden"):
                        continue
                    colors = {k: default_color(v) for k, v in item.get("defaultColors", {}).items()}
                    if len(colors) > 255 or any(len(k.encode()) > 255 for k in colors):
                        continue
                    if models is not None:
                        models[uid] = (item, folder)
                    library[uid] = {
                        "asset_id": uid,
                        "name": str(item["name"]),
                        "categories": [mod["name"], *map(str, categories)],
                        "colors": colors,
                        "collision": bool(item.get("col")),
                        "workshop": mod,
                    }
                    if str(item.get("col")).lower().endswith(".obj"):
                        meshes[uid] = mod_path(folder, item["col"])
                except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                    continue
    return meshes


def terrain(hills, rises=()):
    if len(hills) > 128:
        raise ValueError("Use at most 128 hills.")
    for h in hills:
        if not (0 <= h.x <= 64 and 0 <= h.y <= 64 and 2 <= h.radius <= 64 and -64 <= h.height <= 64):
            raise ValueError("Hills need coordinates 0–64, radius 2–64 and height -64 to 64 m.")

    def height(x, y):
        # Only local hills taper to zero at the rim. Neighbours share landscape samples.
        z = sum(r.elevation(x, y) for r in rises)
        if x not in (0, 64) and y not in (0, 64):
            z += sum(
                h.height * max(0, 1 - ((x - h.x) ** 2 + (y - h.y) ** 2) / h.radius**2) ** 2 for h in hills
            )
        if abs(z) > 64:
            raise ValueError("Combined terrain height exceeds ±64 m.")
        return z

    return [[height(x, y) for x in range(0, 65, 2)] for y in range(0, 65, 2)]


def surface_z(grid, x, y):
    i, j = min(int(x / 2), 31), min(int(y / 2), 31)
    u, v = x / 2 - i, y / 2 - j
    a, b = grid[j], grid[j + 1]
    return (1 - v) * ((1 - u) * a[i] + u * a[i + 1]) + v * ((1 - u) * b[i] + u * b[i + 1])


def asset_record(asset, library, grid):
    if asset.asset_id not in library:
        raise ValueError(f"Unknown terrain asset {asset.asset_id}. Use search_assets.")
    if not (0 <= asset.x <= 64 and 0 <= asset.y <= 64 and -128 <= asset.z <= 128):
        raise ValueError("Use tile-local x/y from 0 to 64 and z from -128 to 128 m.")
    maximum = 256 if asset.asset_id == WATER else 32
    if len(asset.scale) != 3 or not all(0 < v <= maximum for v in asset.scale):
        raise ValueError(f"Scale needs three positive factors up to {maximum}.")
    if asset.water:
        if asset.asset_id != WATER or any((asset.yaw, asset.pitch, asset.roll)):
            raise ValueError("Water volumes require an upright water surface.")
        if any(
            abs(pos - 32) + size / 8 > 32 + 1e-6 for pos, size in zip((asset.x, asset.y), asset.scale[::2])
        ):
            raise ValueError("Split water volumes at tile boundaries with studio_water.")
    if not all(math.isfinite(v) for v in (asset.yaw, asset.pitch, asset.roll)):
        raise ValueError("Use finite angles in degrees.")
    # The models are Y-up. Match the editor's upright 90-degree X rotation,
    # then rotate about world Z. The on-disk scale is in metres per game block.
    x, y, z = (math.radians(a % 360) / 2 for a in (90 + asset.pitch, asset.roll, asset.yaw))
    sx, sy, sz = math.sin(x), math.sin(y), math.sin(z)
    cx, cy, cz = math.cos(x), math.cos(y), math.cos(z)
    quat = (
        sx * cy * cz - cx * sy * sz,
        cx * sy * cz + sx * cy * sz,
        cx * cy * sz - sx * sy * cz,
        cx * cy * cz + sx * sy * sz,
    )
    colors = library[asset.asset_id]["colors"]
    if extra := asset.colors.keys() - colors.keys():
        raise ValueError(f"Unknown paint slots {sorted(extra)}. Available slots are {sorted(colors)}.")
    record = bytearray(
        struct.pack(
            "<10f16sB",
            asset.x,
            asset.y,
            asset.z + surface_z(grid, asset.x, asset.y),
            *quat,
            *(s / 4 for s in asset.scale),
            UUID(asset.asset_id).bytes,
            len(colors),
        )
    )
    for key, value in (colors | asset.colors).items():
        label = key.encode()
        record.extend(bytes([len(label)]) + label + bytes.fromhex(rgba(value)))
    return record + b"\0"


def check_cell_size(count, size):
    if count > MAX_CELL_ASSETS or size > MAX_ASSET_BYTES:
        raise ValueError(
            f"Studio cell budget exceeded ({count:,} assets, {size:,} bytes). "
            f"Spread objects across cells. Limits are {MAX_CELL_ASSETS:,} assets and "
            f"{MAX_ASSET_BYTES:,} uncompressed asset bytes per generated cell."
        )


def check_export_size(count, size):
    if count > MAX_EXPORT_ASSETS or size > MAX_EXPORT_BYTES:
        detail = f"{count:,} assets" if count > MAX_EXPORT_ASSETS else f"over {MAX_EXPORT_BYTES:,} asset bytes"
        raise ValueError(
            f"World Builder compatibility limit exceeded ({detail}). "
            f"Spread objects across cells before exporting. Each generated cell allows "
            f"{MAX_EXPORT_ASSETS:,} assets and {MAX_EXPORT_BYTES:,} uncompressed asset bytes."
        )


def compile_tile(tile_uuid, assets, library, grid):
    """Write a v13 header, one cell directory and raw LZ4 blocks like TileEditor.exe."""
    check_export_size(len(assets), 0)
    start = 60 + 388
    buf = bytearray(start)

    def block(raw):
        packed = compress(raw, store_size=False)
        pos = len(buf)
        buf.extend(packed)
        return pos, len(packed), len(raw)

    levels = []
    for level in range(6):
        step = 1 << level
        vertices = b"".join(struct.pack("<fI", h, 0xFFFFFFFF) for row in grid[::step] for h in row[::step])
        # The material grid has twice the vertex resolution on each axis.
        levels.append(block(vertices + bytes(8 * (64 // step + 1) ** 2)))
    for i, column in enumerate(zip(*levels)):
        struct.pack_into("<6I", buf, 60 + i * 24, *column)
    struct.pack_into("<3I", buf, 132, *block(b"\0" + b"\xff" * 16384))
    if assets:
        # Four asset groups, each with count, position, packed and raw sizes.
        records = bytearray()
        nodes = bytearray(b"\x01\x05WATER")
        water_count = 0
        for a in assets:
            row = asset_record(a, library, grid)
            check_export_size(len(assets), len(records) + len(row))
            records.extend(row)
            if a.water:
                # The surface transform also describes its WATER trigger box.
                nodes.extend(row[:40] + b"\x01\x00" + bytes(4))
                water_count += 1
        if water_count:
            struct.pack_into("<4I", buf, 60 + 164, water_count, *block(nodes))
        for i, value in enumerate((len(assets), *block(records))):
            struct.pack_into("<I", buf, 144 + 2 * 4 + i * 16, value)
    struct.pack_into(
        "<4sI16sQ7I", buf, 0, b"TILE", 13, UUID(tile_uuid).bytes, 0, 1, 1, 60, 388, start, len(buf) - start, 0
    )
    return bytes(buf)
