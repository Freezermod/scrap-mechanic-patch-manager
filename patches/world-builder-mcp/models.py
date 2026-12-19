"""Resolve renderables locally. Model coordinates are in Y-up quarter metres."""

from pathlib import Path
import pyjson5
import tempfile
import re
from functools import lru_cache

import assimp_py as ai
import numpy as np

from tile_format import asset_library, workshop_assets
from world_format import footprint


class Models:
    def __init__(self, db):
        from workshop import parts

        self.db = db
        self.items = {}
        library = asset_library(db.game, self.items)
        workshop_assets(db.user, library, self.items)
        self.items.update({k: (item, folder) for k, (_, item, folder) in parts(db.user)[0].items()})

    def resolve(self, uid, ref):
        key, name = ref.replace("\\", "/").split("/", 1)
        mod = self.items[uid][1]
        root = {
            "$CHALLENGE_DATA": self.db.game / "ChallengeData",
            "$GAME_DATA": self.db.game / "Data",
            "$SURVIVAL_DATA": self.db.game / "Survival",
            "$MOD_DATA": mod,
            "$CONTENT_DATA": mod,
        }.get(key)
        if not root:
            raise ValueError("Unknown resource root")
        root = root.resolve()
        path = (root / name).resolve()
        if not path.is_file():
            # The Windows game accepts Workshop paths with inconsistent casing.
            path = root
            for part in Path(name).parts:
                if part in ("..", "/"):
                    raise ValueError("Invalid path")
                candidate = path / part
                if not candidate.exists():
                    candidate = next(
                        (p for p in path.iterdir() if p.name.casefold() == part.casefold()), candidate
                    )
                path = candidate.resolve()
                if not path.is_relative_to(root):
                    raise ValueError("Invalid path")
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Missing asset file " + name)
        return path

    @lru_cache(maxsize=1024)
    def collision(self, uid):
        try:
            ref = self.items[uid][0].get("col")
            if isinstance(ref, str) and ref.lower().endswith(".obj"):
                return footprint(self.resolve(uid, ref))
        except (ValueError, OSError, KeyError):
            pass
        return None

    def lod(self, uid):
        r = self.items[uid][0]["renderable"]
        if isinstance(r, str):
            try:
                r = pyjson5.decode(self.resolve(uid, r).read_text("utf-8-sig"), some=True)
            except pyjson5.Json5Exception as exc:
                raise ValueError("Invalid renderable") from exc
        return r["lodList"][0]

    @lru_cache(maxsize=384)
    def visual(self, uid):
        lod = self.lod(uid)
        path = self.resolve(uid, lod["mesh"])
        if (
            path.suffix.lower() not in (".fbx", ".obj", ".mesh", ".dae", ".glb")
            or path.stat().st_size > 40000000
        ):
            raise ValueError("Unsupported mesh")
        flags = ai.Process_Triangulate | ai.Process_SortByPType
        if path.suffix.lower() == ".dae":
            # Some Fant meshes contain construction lines alongside their triangle sets.
            # Assimp's Python binding accepts only faces. Filter a private copy.
            raw = path.read_bytes()
            with tempfile.NamedTemporaryFile(suffix=".dae") as tmp:
                tmp.write(re.sub(rb"<lines\b[^>]*>.*?</lines>", b"", raw, flags=re.S))
                tmp.flush()
                scene = ai.import_file(tmp.name, flags)
        else:
            scene = ai.import_file(str(path), flags)
        parts = []
        for i, m in enumerate(scene.meshes):
            if scene.materials[m.material_index].get("NAME") == "shadow":
                continue
            if not m.num_faces or m.num_indices != 3 * m.num_faces:
                continue
            # Use the authored vertices. Applying the FBX scene-level unit transform
            # again changes the scale of some vanilla trees and Workshop crates by 100x.
            points = np.asarray(m.vertices).reshape(-1, 3).copy() / 4
            indices = np.asarray(m.indices).reshape(-1, 3).copy()
            if not np.isfinite(points).all() or indices.max() >= len(points):
                raise ValueError("Invalid mesh")
            subs = lod.get("subMeshList", [])
            named = lod.get("subMeshMap", {})
            spec = subs[i] if i < len(subs) else named.get(m.name, {})
            if not spec and named:
                spec = named.get(scene.materials[m.material_index].get("NAME"), {})
            colors = self.db.library[uid]["colors"]
            slot = spec.get("custom", {}).get("color")
            if slot not in colors:
                slot = list(colors)[i] if i < len(colors) else next(iter(colors), None)
            parts.append((points, indices, slot))
        if not parts:
            raise ValueError("Empty mesh")
        return parts

    def parts(self, uid, collision=False):
        if uid.startswith("shape:") and self.db.library.get(uid, {}).get("block"):
            return [(BOX * 0.25, BOX_FACES, "paint")], "block"
        if not collision:
            try:
                return self.visual(uid), "model"
            except (RuntimeError, ValueError, OSError, KeyError, IndexError, TypeError, AttributeError):
                try:
                    path = self.resolve(uid, self.lod(uid)["mesh"])
                    mesh = footprint(path) if path.suffix.lower() == ".obj" else None
                    if mesh:
                        return [
                            (
                                np.asarray(mesh[0]),
                                triangles(mesh[1]),
                                next(iter(self.db.library[uid]["colors"]), None),
                            )
                        ], "model"
                except (ValueError, KeyError, OSError, IndexError, TypeError):
                    pass
        mesh = self.collision(uid)
        if mesh:
            return [(np.asarray(mesh[0]), triangles(mesh[1]), None)], "collision"
        if uid.startswith("shape:") and (box := self.items.get(uid, ({},))[0].get("box")):
            return [(BOX * np.array([box["x"], box["z"], box["y"]]) * 0.25, BOX_FACES, "paint")], "bounds"
        return [(BOX, BOX_FACES, None)], "unknown"


def triangles(faces):
    return np.asarray([(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)], dtype=np.int32)


BOX = np.array([[x, y, z] for x in (-0.5, 0.5) for y in (0, 1) for z in (-0.5, 0.5)])
BOX_FACES = triangles([(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)])


def matrix(a):
    from math import sin, cos, radians

    x, y, z = map(radians, (90 + a.pitch, a.roll, a.yaw))
    cx, cy, cz = cos(x), cos(y), cos(z)
    sx, sy, sz = sin(x), sin(y), sin(z)
    m = np.array(
        [
            [cy * cz, sx * sy * cz - cx * sz, cx * sy * cz + sx * sz, a.x],
            [cy * sz, sx * sy * sz + cx * cz, cx * sy * sz - sx * cz, a.y],
            [-sy, sx * cy, cx * cy, a.z],
        ],
        float,
    )
    m[:, :3] *= a.scale
    return m
