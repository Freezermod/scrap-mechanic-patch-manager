"""Static triangle intersection warnings. Broad phase uses an XY spatial hash."""

import math
from collections import defaultdict

import fcl
import numpy as np

from models import matrix


def intersections(scene, models, focus=None, limit=200, tolerance=0.015):
    if focus is not None and not 0 <= focus < len(scene.objects):
        raise ValueError("Invalid focus index")
    if not 1 <= limit <= 1000 or not 0 <= tolerance <= 1:
        raise ValueError("Invalid limit or tolerance")
    geometry = {}
    bins = defaultdict(list)
    bounds = {}
    cache = {}
    hits = []
    modes = defaultdict(int)

    def get_object(idx):
        if idx not in cache:
            _, _, vertices, indices, _ = bounds[idx]
            mesh = fcl.BVHModel()
            mesh.beginModel(len(vertices), len(indices))
            mesh.addSubModel(vertices, indices)
            mesh.endModel()
            cache[idx] = fcl.CollisionObject(mesh)
        return cache[idx]

    for idx, a in enumerate(scene.objects):
        if a.asset_id not in geometry:
            parts, mode = models.parts(a.asset_id, True)
            if mode == "bounds" or mode == "unknown":
                parts, mode = models.parts(a.asset_id)
            if mode == "unknown":
                geometry[a.asset_id] = None
            else:
                verts, indices = [], []
                count = 0
                for v, f, _ in parts:
                    verts.append(v)
                    indices.append(f + count)
                    count += len(v)
                geometry[a.asset_id] = (np.vstack(verts), np.vstack(indices).astype("i4"), mode)
        if not geometry[a.asset_id]:
            modes["unknown"] += 1
            continue
        vertices, faces, mode = geometry[a.asset_id]
        modes[mode] += 1
        m = matrix(a)
        v = vertices @ m[:, :3].T + m[:, 3]
        low, high = v.min(0), v.max(0)
        bounds[idx] = low, high, v, faces, mode
        x0, y0 = [math.floor(x / 12) for x in low[:2]]
        x1, y1 = [math.floor(x / 12) for x in high[:2]]
        if (x1 - x0 + 1) * (y1 - y0 + 1) > 20000:
            raise ValueError("Oversized geometry")
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                bins[x, y].append(idx)
    seen = set()
    for bucket in bins.values():
        if focus is not None and focus not in bucket:
            continue
        for j, i in enumerate(bucket):
            if focus is not None and i != focus:
                continue
            lo, hi, _, _, mode = bounds[i]
            for k in bucket if focus is not None else bucket[:j]:
                if k == i or (i, k) in seen:
                    continue
                seen.add((i, k))
                otherlo, otherhi, _, _, othermode = bounds[k]
                if np.any(np.minimum(hi, otherhi) - np.maximum(lo, otherlo) <= tolerance):
                    continue
                if fcl.collide(get_object(i), get_object(k), fcl.CollisionRequest(), fcl.CollisionResult()):
                    hits.append(dict(a=i, b=k, geometry=[mode, othermode]))
                    if len(hits) >= limit:
                        return dict(pairs=hits, limited=True, coverage=dict(modes))
    return dict(pairs=hits, limited=False, coverage=dict(modes))


def clearance(
    scene,
    models,
    subjects,
    obstacles,
    margin=0.0,
    vertical_gap=0.1,
    limit=100,
    matching_tops=False,
    above_only=False,
):
    """Compare yaw-aligned visual envelopes, including containment and objects resting on surfaces."""
    if not 0 <= margin <= 64 or not 0 <= vertical_gap <= 64 or not 1 <= limit <= 1000:
        raise ValueError("Use distances from 0 to 64 metres and a limit from 1 to 1000.")
    left, right = set(subjects), set(obstacles)
    if not left or not right or min(left | right) < 0 or max(left | right) >= len(scene.objects):
        raise ValueError("Supply two nonempty lists of valid scene indices.")
    boxes, vertices, missing = {}, {}, []
    bins = defaultdict(list)
    cells = {}
    for i in sorted(left | right):
        a = scene.objects[i]
        if a.asset_id not in vertices:
            parts, mode = models.parts(a.asset_id)
            vertices[a.asset_id] = None if mode == "unknown" else np.vstack([p[0] for p in parts])
        v = vertices[a.asset_id]
        if v is None:
            missing.append(i)
            continue
        m = matrix(a)
        pts = v @ m[:, :3].T + m[:, 3]
        t = math.radians(a.yaw)
        axes = np.array([[math.cos(t), math.sin(t)], [-math.sin(t), math.cos(t)]])
        local = pts[:, :2] @ axes.T
        lo, hi = local.min(0), local.max(0)
        center, radius = (lo + hi) / 2 @ axes, (hi - lo) / 2
        span = radius @ abs(axes) + margin
        x, y = np.floor((center - span) / 16).astype(int)
        X, Y = np.floor((center + span) / 16).astype(int)
        if (int(X - x) + 1) * (int(Y - y) + 1) > 20000:
            raise ValueError("Oversized geometry")
        boxes[i] = (center, radius, axes, pts[:, 2].min(), pts[:, 2].max())
        level = math.floor(boxes[i][4] / 0.01) if matching_tops else 0
        levels = (level - 1, level, level + 1) if matching_tops else (0,)
        cells[i] = [(u, w, h) for u in range(x, X + 1) for w in range(y, Y + 1) for h in levels]
        if i in right:
            for cell in cells[i]:
                bins[cell].append(i)

    hits = []
    for i in sorted(left & boxes.keys()):
        center, radius, axes, low, high = boxes[i]
        candidates = {j for cell in cells[i] for j in bins[cell]}
        for j in sorted(candidates):
            if i == j or (j < i and j in left and i in right):
                continue
            other, extent, basis, bottom, top = boxes[j]
            if above_only and high <= top + 1e-5:
                continue
            if matching_tops and abs(high - top) > 0.002:
                continue
            gap = max(low - top, bottom - high)
            if gap > vertical_gap + 1e-5:
                continue
            # Project both footprints onto the four possible separating axes.
            directions = np.vstack((axes, basis))
            reach = abs(directions @ axes.T) @ radius + abs(directions @ basis.T) @ extent
            overlap = (reach - abs(directions @ (other - center))).min()
            if overlap + margin > 1e-5:
                hits.append(
                    {
                        "a": i,
                        "b": j,
                        "xy": center.round(3).tolist(),
                        "overlap": float(overlap),
                        "vertical_gap": float(gap),
                    }
                )
                if len(hits) >= limit:
                    return {"pairs": hits, "limited": True, "missing": missing}
    return {"pairs": hits, "limited": False, "missing": missing}


def collection_clearance(
    d,
    scene,
    models,
    source,
    target,
    paint="",
    margin=0,
    vertical_gap=0.1,
    limit=100,
    matching_tops=False,
    above_only=False,
):
    """Compare whole branches without paging thousands of object indices through the MCP."""
    from studio import members

    left, right = members(d, source), members(d, target)
    if paint:
        color = paint.lstrip("#").lower()
        if len(color) != 6 or any(c not in "0123456789abcdef" for c in color):
            raise ValueError("Choose a six-digit RGB paint value.")
        right = {
            i
            for i in right
            if any(value.lstrip("#")[:6].lower() == color for value in scene.objects[i].colors.values())
        }
        if not right:
            raise ValueError("No objects in that collection match the paint.")
    return clearance(scene, models, left, right, margin, vertical_gap, limit, matching_tops, above_only)
