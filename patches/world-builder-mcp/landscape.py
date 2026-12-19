"""World-space construction helpers for the local World Builder bridge."""

import math
import tempfile
from collections import defaultdict
from copy import copy
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path

from tile_format import DENSE_CELL, Asset, compile_tile, surface_z, terrain
from world_format import Placement, compile_world, footprint, transformed

# Measured in metres from the unscaled collision meshes of Terrain Assets by Lord Pain.
STRAIGHT = "e3dfef33-2656-411a-8563-ce197fe984cd"
LEFT = "80f894b6-24e1-41ad-a4ca-0817f9bca3cc"
RIGHT = "1fc615ab-30af-4583-84b7-bb89f48f071e"


def rail_joins(assets, meshes, closed):
    """Compare both rail heads after transforming the installed collision mesh around its pivot."""
    ends = {}
    previous = first = None
    worst = 0.0

    def mismatch(a, b):
        return max(min(math.dist(p, q) for q in b) for p in a)

    for row in assets:
        a = Asset(**row)
        uid = a.asset_id
        if uid not in ends:
            if uid not in meshes or not (mesh := footprint(meshes[uid])):
                return None
            # End planes are perpendicular to the entry and exit tangents.
            turn = {LEFT: -1, RIGHT: 1, STRAIGHT: 0}[uid]
            top = [p for p in mesh[0] if p[1] > 0.475]
            if not top:
                return None
            start = min(-z for x, y, z in top)
            end = max(turn * x - z for x, y, z in top)
            entry = [p for p in top if -p[2] - start < 0.0001]
            exit_points = [p for p in top if end - (turn * p[0] - p[2]) < 0.0001]
            if not (4 <= len(entry) <= 64 and 4 <= len(exit_points) <= 64):
                return None
            ends[uid] = entry, exit_points
        entry, exit_points = ends[uid]
        current = list(transformed(a, entry))
        if previous is None:
            first = current
        else:
            worst = max(worst, mismatch(previous, current), mismatch(current, previous))
        previous = list(transformed(a, exit_points))
    if closed:
        worst = max(worst, mismatch(first, previous), mismatch(previous, first))
    return worst


def rail_route(library, x, y, heading, steps, closed, meshes):
    if not all(math.isfinite(n) and abs(n) <= 1e6 for n in (x, y, heading)):
        raise ValueError("Invalid route origin or heading.")
    start = (x, y, heading)
    assets = []
    gauge = 0.724

    def add(uid, scale):
        if uid not in library:
            raise ValueError("Install Terrain Assets by Lord Pain and restart the MCP server.")
        if len(assets) >= 1024:
            raise ValueError("Limit the route to 1024 rail pieces.")
        assets.append(
            asdict(
                Asset(
                    uid,
                    x - 1.625 * gauge * s,
                    y + 1.625 * gauge * c,
                    yaw=(heading - 90) % 360,
                    scale=(gauge, 1, scale),
                )
            )
        )

    for step in steps:
        angle = math.radians(heading % 360)
        c, s = math.cos(angle), math.sin(angle)
        if step in ("left", "right"):
            sign = 1 if step == "left" else -1
            add(LEFT if sign == 1 else RIGHT, gauge)
            # The authored end is slightly different from an ideal circular arc.
            x += gauge * (54.125 * c - sign * 22.75 * s)
            y += gauge * (54.125 * s + sign * 22.75 * c)
            heading += 45 * sign
        else:
            if not isinstance(step, (int, float)) or not 0.25 <= step <= 16384:
                raise ValueError('Use straight lengths in metres (0.25–16384), "left", or "right".')
            n = math.ceil(step / 16)
            for _ in range(n):
                add(STRAIGHT, step / n / 16)
                x += step / n * c
                y += step / n * s
    if not assets:
        raise ValueError("Supply at least one route step.")
    gap = math.hypot(x - start[0], y - start[1])
    error = abs(math.remainder(heading - start[2], 360))
    if closed and (gap > 0.001 or error > 0.001):
        raise ValueError(
            f"Route misses start by ({x - start[0]:.5f}, {y - start[1]:.5f}) m and {error:g} degrees."
        )
    mismatch = rail_joins(assets, meshes, closed)
    if mismatch is not None and mismatch > 0.001:
        raise ValueError(f"Rail collision mesh endpoints differ by {mismatch:.5f} m.")
    return {
        "assets": assets,
        "max_join_gap_m": mismatch,
        "end": [x, y, heading % 360],
        "gap_m": gap,
        "heading_error_deg": error,
    }


def fit_to_ground(a, mesh, ground, envelope):
    """Fit a rigid path segment to a plane sampled over its yaw-aligned collision box."""
    if a.pitch or a.roll or not mesh:
        raise ValueError("Ground fitting requires an upright asset with an OBJ collision mesh.")
    yaw = math.radians(a.yaw % 360)
    c, s = math.cos(yaw), math.sin(yaw)
    xs, ys, zs = zip(*transformed(replace(a, x=0, y=0, z=0, yaw=0), mesh[0]))
    u, v = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    w, d = (max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2
    if min(w, d) < 0.001:
        raise ValueError("Cannot fit a zero-width footprint.")

    def height(i, j):
        return envelope(a.x + c * i - s * j, a.y + s * i + c * j)

    # Opposing sample pairs across the whole surface reduce roll at slope transitions.
    offsets = (-1, 0, 1)
    dx = sum(height(u + w, v + t * d) - height(u - w, v + t * d) for t in offsets) / (6 * w)
    dy = sum(height(u + t * w, v + d) - height(u + t * w, v - d) for t in offsets) / (6 * d)
    intercept = max(height(i, j) - dx * i - dy * j for i in (u - w, u, u + w) for j in (v - d, v, v + d))
    base = ground(a.x, a.y)
    return replace(
        a,
        roll=-math.degrees(math.atan(dx)),
        pitch=math.degrees(math.atan(dy / math.hypot(1, dx))),
        z=a.z + intercept - base + max(zs) * (math.sqrt(1 + dx * dx + dy * dy) - 1),
    )


def landscape(
    db, name, size, assets, rises, stock, dry_run, follow_ground=(), *, grids=None, native_base=None
):
    """Validate a new world, then stage native projects before publishing any of them."""
    if size not in (4, 8, 16, 20, 32) or len(rises) > 128:
        raise ValueError("Use size 4, 8, 16, 20 or 32 with at most 128 rises.")
    world = db.new(name, "World")
    world["size"] = size
    from projects import add_grid, merge_native

    if native_base:
        world["native_base"] = native_base
    grids = grids or {}
    edge = size * 32
    by_cell = defaultdict(list)
    surfaces = defaultdict(list)
    for r in rises:
        if not (
            0 <= r.flat_radius < r.radius <= 2 * edge
            and -64 <= r.height <= 64
            and -edge <= r.x <= edge
            and -edge <= r.y <= edge
        ):
            raise ValueError(
                "Use a rise centred in the world, height ±64 m and 0 ≤ flat_radius < radius ≤ world width."
            )
        for x in range(-size // 2, size // 2):
            for y in range(-size // 2, size // 2):
                u, v = r.x - 64 * x, r.y - 64 * y
                if math.hypot(max(-u, 0, u - 64), max(-v, 0, v - 64)) < r.radius:
                    surfaces[x, y].append(replace(r, x=u, y=v))

    @lru_cache(maxsize=128)
    def grid(x, y):
        points = terrain([], surfaces.get((x, y), ()))
        return add_grid(points, grids[x, y]) if (x, y) in grids else points

    def ground(x, y):
        return surface_z(grid(math.floor(x / 64), math.floor(y / 64)), x % 64, y % 64)

    def envelope(x, y):
        # In World Builder a coarser terrain LOD can rise through paving at the foot
        # of a slope. Clear the fine and 16 m interpolants at the same sample points.
        points = grid(math.floor(x / 64), math.floor(y / 64))
        u, v = x % 64 / 16, y % 64 / 16
        i, j = int(u) * 8, int(v) * 8
        u, v = u % 1, v % 1
        coarse = (1 - v) * ((1 - u) * points[j][i] + u * points[j][i + 8]) + v * (
            (1 - u) * points[j + 8][i] + u * points[j + 8][i + 8]
        )
        return max(coarse, ground(x, y))

    fit = set(follow_ground)
    if len(fit) != len(follow_ground) or any(i < 0 or i >= len(assets) for i in fit):
        raise ValueError("Use distinct zero-based asset indices for follow_ground.")
    uneven = []
    for i, a in enumerate(assets):
        if not (-edge <= a.x < edge and -edge <= a.y < edge):
            raise ValueError(f"Asset {i} is outside [-{edge}, {edge}) m.")
        x, y = math.floor(a.x / 64), math.floor(a.y / 64)
        if i in fit or a.asset_id in (STRAIGHT, LEFT, RIGHT):
            path = db.meshes.get(a.asset_id)
            mesh = footprint(path) if path else None
            # Validate the transform before using it to sample terrain.
            if not all(math.isfinite(n) for n in (a.yaw, a.pitch, a.roll, a.z)) or not all(
                0 < n <= 32 for n in a.scale
            ):
                raise ValueError(f"Invalid transform at asset {i}.")
            if i in fit:
                a = fit_to_ground(a, mesh, ground, envelope)
            elif mesh and rises:
                base = ground(a.x, a.y)
                if any(abs(ground(u, v) - base) > 0.01 for u, v, _ in transformed(a, mesh[0])):
                    uneven.append(i)
        by_cell[x, y].append(replace(a, x=a.x - x * 64, y=a.y - y * 64))
    keys = sorted(by_cell.keys() | surfaces.keys() | grids.keys())
    tiles = {}
    placements = list(stock)
    catalog = db.stock.copy()
    if any(p.tile_id not in catalog for p in stock):
        raise ValueError("Only stock tiles can supplement a landscape.")
    for x, y in keys:
        tile = db.new(f"{name} ({x},{y})", "Tile")
        uid = tile["id"]
        tile["rises"] = [asdict(r) for r in surfaces[x, y]]
        if (x, y) in grids:
            tile["base_grid"] = grids[x, y]
        tiles[x, y] = tile
        catalog[uid] = {"name": tile["name"], "path": "", "size": 1}
        placements.append(Placement(uid, x, y))
        try:
            compile_tile(uid, by_cell[x, y], db.library, grid(x, y))
        except ValueError as e:
            raise ValueError(f"Cell ({x}, {y}) — {e}") from e
    layout = compile_world(size, placements, catalog)
    if native_base:
        merge_native(layout, native_base)
    summary = {
        "generated_tiles": len(keys),
        "dense_cells": [
            {"x": x, "y": y, "assets": len(by_cell[x, y])}
            for x, y in keys
            if len(by_cell[x, y]) >= DENSE_CELL
        ],
        "fitted_assets": len(fit),
        "rails_on_uneven_ground": uneven,
        "assets": len(assets),
        "dry_run": dry_run,
        "busiest_cell": max(map(len, by_cell.values()), default=0),
    }
    if dry_run:
        return summary
    with tempfile.TemporaryDirectory(dir=db.root) as folder:
        staged = copy(db)
        staged.user = Path(folder)
        staged.root = staged.user / ".world-builder-mcp"
        staged.root.mkdir()
        for key, tile in tiles.items():
            staged.save_tile(tile, by_cell[key], [])
        staged.save_world(world, placements)
        moved = []
        try:
            for p in [*tiles.values(), world]:
                dest = db.folder(p)
                dest.parent.mkdir(exist_ok=True)
                for source, target in [(staged.root / p["id"], db.root / p["id"]), (staged.folder(p), dest)]:
                    if target.exists() or target.is_symlink():
                        raise ValueError("New project path already exists.")
                    source.rename(target)
                    moved.append((source, target))
        except (OSError, ValueError):
            for source, target in reversed(moved):
                target.rename(source)
            raise
    return db.summary(world) | summary
