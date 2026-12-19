"""World Builder v1 cell maps and local top-down planning views."""

import math
import struct
from dataclasses import dataclass
from functools import lru_cache
from html import escape
from io import BytesIO

from PIL import Image, ImageDraw

from tile_format import rgba


@dataclass
class Placement:
    tile_id: str
    x: int
    y: int
    rotation: int = 0


def builtin_tiles(game):
    folder = game / "Data/Terrain/Tiles/CreativeTiles"
    result = {}
    for path in sorted(folder.glob("*.tile")):
        with path.open("rb") as stream:
            header = stream.read(40)
        if len(header) != 40 or header[:4] != b"TILE":
            continue
        width, height = struct.unpack_from("<II", header, 32)
        if width == height and width in (1, 2, 4, 8):
            key = "stock:" + path.stem
            result[key] = {
                "tile_id": key,
                "name": path.stem,
                "size": width,
                "path": "$GAME_DATA/Terrain/Tiles/CreativeTiles/" + path.name,
            }
    return result


def compile_world(size, placements, tiles):
    if size not in (4, 8, 16, 20, 32):
        raise ValueError("World size must be 4, 8, 16, 20 or 32 cells.")
    first = -size // 2
    axis = range(first, first + size)
    corners = range(first, first + size + 1)
    cells = {
        (x, y): {"x": x, "y": y, "offsetX": 0, "offsetY": 0, "path": "", "rotation": 0}
        for y in axis
        for x in axis
    }
    dependencies = {}
    for p in placements:
        t = tiles[p.tile_id]
        if p.rotation not in range(4):
            raise ValueError("Use rotation 0, 1, 2 or 3 quarter turns.")
        if t.get("contentId"):
            dependencies[t["contentId"]] = {k: t[k] for k in ("contentId", "steamFileId")} | {
                "name": t["path"].split("/")[-1]
            }
        elif not p.tile_id.startswith(("stock:", "linked:")):
            dependencies[p.tile_id] = {"contentId": p.tile_id, "name": t["name"] + ".tile", "steamFileId": 0}
        n = t["size"]
        for dy in range(n):
            for dx in range(n):
                key = (p.x + dx, p.y + dy)
                if key not in cells:
                    raise ValueError(f"Cell {key} is outside the world ({first} through {-first - 1}).")
                cell = cells[key]
                if cell["path"]:
                    raise ValueError(f"Tiles overlap at {key}. Clear the other tile at its anchor first.")
                u, v = dx, dy
                for _ in range(p.rotation):
                    u, v = v, n - 1 - u
                cell.update(offsetX=u, offsetY=v, rotation=p.rotation, path=t["path"])
    return {
        "version": 1,
        "cellData": list(cells.values()),
        "dependencies": list(dependencies.values()),
        "cornerData": [{"x": x, "y": y, "type": 0} for y in corners for x in corners],
    }


def png(image):
    data = BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


@lru_cache(maxsize=64)
def footprint(path):
    """Read the local OBJ collision mesh for a planning view, without loading materials."""
    try:
        if not path.is_file() or path.stat().st_size > 2_000_000:
            return None
        points, faces = [], []
        for line in path.read_text("utf-8", errors="replace").splitlines():
            fields = line.split()
            if not fields:
                continue
            if fields[0] == "v":
                x, y, z = map(float, fields[1:4])
                if not (abs(x) <= 4096 and abs(y) <= 4096 and abs(z) <= 4096):
                    return None
                points.append((x / 4, y / 4, z / 4))
            elif fields[0] == "f" and 4 <= len(fields) <= 17:
                indices = [int(f.split("/", 1)[0]) - 1 for f in fields[1:]]
                if min(indices) < 0 or max(indices) >= len(points):
                    return None
                faces.append(indices)
            if len(points) > 12000 or len(faces) > 12000:
                return None
        if faces:
            return points, faces
    except (OSError, ValueError):
        return None


def transformed(asset, points):
    """Same X, Y, Z Euler order, pivot, and model axes as tile_format.asset_record."""
    ax, ay, az = (math.radians(a % 360) for a in (90 + asset.pitch, asset.roll, asset.yaw))
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    width, height, depth = asset.scale
    for u, v, w in points:
        x, y, z = u * width, v * height, w * depth
        y, z = y * cx - z * sx, y * sx + z * cx
        x, z = x * cy + z * sy, z * cy - x * sy
        yield (asset.x + x * cz - y * sz, asset.y + x * sz + y * cz, asset.z + z)


def measure(assets, library, meshes):
    if len(assets) > 128:
        raise ValueError("Measure at most 128 assets at a time.")
    results = []
    for a in assets:
        if a.asset_id not in library:
            raise ValueError(f"Unknown terrain asset {a.asset_id}. Use search_assets.")
        if not all(
            math.isfinite(n) and abs(n) <= 1e6 for n in (a.x, a.y, a.z, a.pitch, a.roll, a.yaw)
        ) or not all(0 < s <= 32 for s in a.scale):
            raise ValueError("Use finite transforms and scale factors in (0, 32].")
        bounds = None
        if a.asset_id in meshes and (mesh := footprint(meshes[a.asset_id])):
            axes = list(zip(*transformed(a, mesh[0])))
            bounds = {key: [round(fn(axis), 6) for axis in axes] for key, fn in (("min", min), ("max", max))}
        results.append({"asset_id": a.asset_id, "name": library[a.asset_id]["name"], "bounds": bounds})
    return results


def tile_view(grid, assets, library, meshes):
    image = Image.new("RGB", (33, 33))
    for y, row in enumerate(grid):
        for x, h in enumerate(row):
            shift = round(60 * math.tanh(h / 10))
            image.putpixel((x, 32 - y), (106 + shift, 147 + shift, 93 + shift))
    image = image.resize((512, 512), Image.Resampling.BICUBIC)
    draw = ImageDraw.Draw(image)
    for i in range(64, 512, 64):
        draw.line((i, 0, i, 512), fill="#7fa376")
        draw.line((0, i, 512, i), fill="#7fa376")
    # A model's origin selects its cell, but its mesh may extend into the next cell.
    # Keep the usual 16 m padding for small objects. Expand to a full cell for long curves.
    margin = 128
    # Retain mesh references, not a transformed vertex list for every instance.
    # Large Workshop builds can repeat the same mesh hundreds of thousands of times.
    shapes = {}
    tops = [a.z for a in assets]
    for i, a in enumerate(assets):
        if a.asset_id in meshes and (mesh := footprint(meshes[a.asset_id])):
            points = list(transformed(a, mesh[0]))
            tops[i] = max(z for x, y, z in points)
            shape = [(8 * x, 8 * (64 - y)) for x, y, _ in points]
            if any(min(x, y) < -128 or max(x, y) > 640 for x, y in shape):
                margin = 512
            shapes[a.asset_id] = mesh
    layer = Image.new("RGBA", (512 + margin * 2, 512 + margin * 2))
    draw = ImageDraw.Draw(layer)
    # Preserve the author’s order for low paving and markings. Comparing the
    # highest corners alone would put wide uphill pavements above the road.
    for i in sorted(range(len(assets)), key=lambda j: max(1, tops[j])):
        a = assets[i]
        colors = library[a.asset_id]["colors"] | a.colors
        color = rgba(next(iter(colors.values()), "ebecdc"))
        x, y = margin + a.x * 8, margin + (64 - a.y) * 8
        r = max(4, min(28, 10 * a.scale[0]))
        angle = math.radians(a.yaw % 360)
        if a.asset_id in shapes:
            points, faces = shapes[a.asset_id]
            shape = [(margin + 8 * u, margin + 8 * (64 - v)) for u, v, _ in transformed(a, points)]
            paint = "#" + rgba(colors.get("Roof", color))[:6]
            for face in faces:
                draw.polygon([shape[i] for i in face], fill=paint)
            continue
        draw.ellipse((x - r, y - r, x + r, y + r), fill="#" + color[:6], outline="#20342e", width=2)
        draw.line((x, y, x + r * math.cos(angle), y - r * math.sin(angle)), fill="#ffffff", width=2)
    center = (margin, margin, margin + 512, margin + 512)
    overlay = layer.crop(center)
    image.paste(overlay, mask=overlay)
    layer.paste((0, 0, 0, 0), center)
    return image, layer


def world_view(size, placements, tiles, root):
    image = Image.new("RGB", (640, 640), "#263a38")
    draw = ImageDraw.Draw(image)
    step = 640 // size
    for p in placements:
        tile = tiles[p.tile_id]
        x, y = (p.x + size // 2) * step, (size // 2 - p.y - tile["size"]) * step
        side = tile["size"] * step
        if p.tile_id.startswith(("stock:", "linked:")):
            draw.rectangle((x, y, x + side - 1, y + side - 1), fill="#b29365")
        else:
            with Image.open(root / p.tile_id / "map.png") as thumb:
                image.paste(thumb.resize((side, side)).rotate(p.rotation * 90), (x, y))
    for p in placements:
        if tiles[p.tile_id].get("overhang"):
            x, y = (p.x + size // 2) * step, (size // 2 - p.y - 1) * step
            with Image.open(root / p.tile_id / "overhang.png") as layer:
                pad = round(step * (layer.width - 512) / 1024)
                obj = layer.resize((step + 2 * pad,) * 2).rotate(p.rotation * 90)
                image.paste(obj, (x - pad, y - pad), obj)
    for i in range(step, 640, step):
        draw.line((i, 0, i, 640), fill="#43564e")
        draw.line((0, i, 640, i), fill="#43564e")
    return image


def preview(name, size, placements, tiles):
    # Only relative files, so a preview works with no local web server.
    page = [
        f"""<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="3">
<title>{escape(name)} · Scrap Mechanic</title>
<style>
body{{background:#102122;color:#e1ece3;font:15px system-ui;margin:2vh auto;width:min(92vw,78vh)}}
nav{{display:flex;align-items:center;gap:6px;margin:12px 0;flex-wrap:wrap}}
nav b{{font-weight:400;margin-right:auto;color:#afcbc5}}
a{{background:#25413d;color:#fff;padding:5px 10px;border-radius:5px;text-decoration:none}}
a:hover,a:focus-visible{{background:#42746a}}
section{{overflow:hidden;aspect-ratio:1}}
#detail:target ~ section main{{transform:scale(2)}}
#centre:target ~ section main{{transform:scale(4)}}
h1{{font-size:24px;margin:0}} p{{color:#afcbc5}}
main{{display:grid;grid-template:repeat({size},1fr)/repeat({size},1fr);aspect-ratio:1;background:#263a38;overflow:hidden}}
div{{min-width:0;min-height:0;outline:1px solid #526660;display:grid;place-items:center;position:relative}}
img{{width:100%;height:100%;object-fit:contain}}
.overhang{{position:absolute;top:-25%;left:-25%;width:150%;height:150%;z-index:1;pointer-events:none}}
.wide{{top:-100%;left:-100%;width:300%;height:300%}}
.stock{{overflow:hidden;background:#826639;font-size:11px}}
</style><h1>{escape(name)}</h1><span id="detail"></span><span id="centre"></span>
<nav><b>Live plan · {size} × {size} · North ↑</b><a href="#">Full map</a><a href="#detail">2×</a><a href="#centre">4×</a></nav>
<section><main>"""
    ]
    for p in placements:
        tile = tiles[p.tile_id]
        n = tile["size"]
        col, row = p.x + size // 2 + 1, size // 2 - p.y - n + 1
        label = escape(tile["name"])
        stock = p.tile_id.startswith(("stock:", "linked:"))
        content = (
            label
            if stock
            else f'<img style="transform:rotate({-90 * p.rotation}deg)" src="../{p.tile_id}/map.png">'
        )
        if tile.get("overhang"):
            content += f'<img class="overhang" onload="this.classList.toggle(&quot;wide&quot;, this.naturalWidth>768)" style="transform:rotate({-90 * p.rotation}deg)" src="../{p.tile_id}/overhang.png">'
        page.append(
            f'<div class="{"stock" if stock else ""}" title="{label} ({p.x}, {p.y}) · {90 * p.rotation}°" '
            f'style="grid-column:{col}/span {n};grid-row:{row}/span {n}">{content}</div>'
        )
    page.append(
        "</main></section><p>Hover for tile coordinates. Tan cells use stock tiles. Asset footprints are approximate.</p>"
    )
    return "".join(page).encode()
