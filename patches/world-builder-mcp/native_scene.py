"""Read installed tile terrain and renderable records without rewriting native data."""

import json
import math
import struct
from uuid import UUID

import numpy as np
from lz4.block import decompress, LZ4BlockError

from tile_format import MAX_ASSET_BYTES, MAX_CELL_ASSETS, Asset


def installed_tiles(game, user):
    """Index actual files, including local Tile Editor and installed Workshop content."""
    entries = {}
    for root, token in (
        (game / "Data", "$GAME_DATA"),
        (game / "Survival", "$SURVIVAL_DATA"),
        (user / "Tiles", None),
        (user / "Mods", None),
    ):
        files = (root / "Terrain/Tiles").rglob("*.tile") if token else root.glob("*/*.tile")
        for path in sorted(files):
            try:
                if path.is_symlink() or path.parent.is_symlink():
                    continue
                with path.open("rb") as f:
                    header = f.read(60)
                magic, version, _, _, n, h, offset, stride, *_ = struct.unpack("<4sI16sQ7I", header)
                if magic != b"TILE" or n != h or n not in (1, 2, 4, 8, 16, 32):
                    continue
                row = dict(size=n, name=path.stem, file=path, version=version)
                if token:
                    ref = token + "/" + path.relative_to(root).as_posix()
                    key = (
                        "stock:" + path.stem
                        if path.parent == game / "Data/Terrain/Tiles/CreativeTiles"
                        else "linked:" + ref
                    )
                    row["source"] = "Game"
                else:
                    meta = json.loads((path.parent / "description.json").read_text("utf-8-sig"))
                    uid = str(UUID(meta["localId"]))
                    ref = f"$CONTENT_{uid}/{path.name}"
                    key = "linked:" + uid
                    row.update(
                        contentId=uid,
                        steamFileId=int(meta.get("fileId") or 0),
                        source="Workshop" if root.name == "Mods" else "Local",
                    )
                row.update(path=ref, tile_id=key)
                entries.setdefault(key, row)
            except (OSError, ValueError, KeyError, TypeError, struct.error):
                continue
    return entries


def read_tile(path):
    if path.stat().st_size > 256 * 1024**2:
        raise ValueError("Tile exceeds 256 MiB.")
    data = path.read_bytes()
    if len(data) < 60 or data[:4] != b"TILE":
        raise ValueError("Invalid tile header")
    version = struct.unpack_from("<I", data, 4)[0]
    n, h, base, stride = struct.unpack_from("<4I", data, 32)
    if (
        n != h
        or n not in (1, 2, 4, 8, 16, 32)
        or base < 60
        or base + n * n * stride > len(data)
        or (version, stride) not in {(5, 164), (6, 196), (11, 388), (12, 388), (9, 292), (13, 388), (15, 388)}
    ):
        raise ValueError(f"Unsupported tile layout v{version} ({stride})")

    def block(pos, packed, raw, limit=16 * 1024**2):
        if not (base + n * n * stride <= pos < pos + packed <= len(data) and 0 < raw <= limit):
            raise ValueError("Invalid tile block range")
        try:
            out = decompress(data[pos : pos + packed], raw)
        except LZ4BlockError as exc:
            raise ValueError("Invalid compressed tile block") from exc
        if len(out) != raw:
            raise ValueError("Unexpected tile block length")
        return out

    grids = {}
    objects = []
    for cell in range(n * n):
        start = base + stride * cell
        x, y = cell % n, cell // n
        terrain = block(*struct.unpack_from("<13I", data, start)[::6])
        heights = np.frombuffer(terrain, dtype="<f4", count=2178)[::2].reshape(33, 33)
        if not np.isfinite(heights).all():
            raise ValueError("Nonfinite terrain")
        grids[x, y] = heights
        for group in range(4):
            count, pos, packed, raw = struct.unpack_from("<13I", data, start + 84 + 4 * group)[::4]
            if not count:
                continue
            if count > raw // 57 or len(objects) + count > MAX_CELL_ASSETS:
                raise ValueError("Tile asset limit exceeded")
            buf = block(pos, packed, raw, MAX_ASSET_BYTES)
            i = 0
            try:
                for _ in range(count):
                    px, py, pz, a, b, c, d, s, t, u, uid, num = struct.unpack_from("<10f16sB", buf, i)
                    i += 57
                    colors = {}
                    for _ in range(num):
                        length = buf[i]
                        key = buf[i + 1 : i + 1 + length].decode()
                        i += 1 + length
                        colors[key] = buf[i : i + 4].hex()
                        i += 4
                    if version >= 12:
                        i += 1 + buf[i]
                    if not all(map(math.isfinite, (px, py, pz, a, b, c, d, s, t, u))):
                        raise ValueError("Nonfinite tile transform")
                    norm = math.hypot(a, b, c, d)
                    if norm < 1e-8:
                        raise ValueError("Invalid rotation")
                    a, b, c, d = a / norm, b / norm, c / norm, d / norm
                    pitch = math.degrees(math.atan2(2 * (d * a + b * c), 1 - 2 * (a * a + b * b))) - 90
                    roll = math.degrees(math.asin(max(-1, min(1, 2 * (d * b - c * a)))))
                    yaw = math.degrees(math.atan2(2 * (d * c + a * b), 1 - 2 * (b * b + c * c)))
                    if abs(roll) > 89.99999:
                        pitch = -90
                        yaw = math.degrees(2 * math.atan2(c, d))
                    objects.append(
                        Asset(
                            str(UUID(bytes=uid)),
                            64 * x + px,
                            64 * y + py,
                            pz,
                            yaw,
                            (4 * s, 4 * t, 4 * u),
                            colors,
                            pitch,
                            roll,
                        )
                    )
                    objects[-1].cell = (x, y)
            except (struct.error, IndexError, UnicodeError) as exc:
                raise ValueError(f"Unsupported renderable data in cell {cell}") from exc
            if i != len(buf):
                raise ValueError(f"Unexpected renderable length in cell {cell}")
    return grids, objects


def rotate(x, y, extent, turns):
    for _ in range(turns):
        x, y = extent - y, x
    return x, y


def native_world(path, library):
    return native_world_data(json.loads(path.read_text("utf-8-sig")), library)


def native_world_data(data, library):
    cells = data["cellData"]
    n = math.isqrt(len(cells))
    if data["version"] not in (1, 2) or n * n != len(cells) or n not in (4, 8, 16, 20, 32):
        raise ValueError("Unsupported world layout")
    paths = {t["path"].casefold(): k for k, t in library.items()}
    missing = set()
    occupied = set()
    tiles = []
    for cell in cells:
        x, y = cell["x"], cell["y"]
        if (x, y) in occupied or not (-n // 2 <= x < n // 2 and -n // 2 <= y < n // 2):
            raise ValueError("Invalid world cell")
        occupied.add((x, y))
        if not cell["path"]:
            continue
        ref = cell["path"].replace("\\", "/").casefold()
        key = paths.get(ref)
        if not key and ref.startswith("$content_"):
            key = "linked:" + ref.split("/")[0][9:]
        if key not in library:
            missing.add(cell["path"])
            continue
        r = cell["rotation"]
        span = library[key]["size"]
        if r not in range(4) or any(cell[k] not in range(span) for k in ("offsetX", "offsetY")):
            raise ValueError("Invalid tile offsets or rotation")
        tiles.append(dict(cell, tile_id=key))
    return n, tiles, sorted(missing), data
