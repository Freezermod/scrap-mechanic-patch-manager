"""Store editable recipes separately from game content and guard external changes."""

import hashlib
import json
import re
import tempfile
from dataclasses import asdict
from pathlib import Path
from uuid import UUID, uuid4

from tile_format import (
    Asset,
    Hill,
    Rise,
    asset_library,
    compile_tile,
    terrain,
    workshop_assets,
)
from world_format import (
    Placement,
    builtin_tiles,
    compile_world,
    png,
    preview,
    tile_view,
    world_view,
)


def add_grid(grid, base):
    if len(base) != 33 or any(len(row) != 33 for row in base):
        raise ValueError("Expected a 33 by 33 height field")
    result = [[a + b for a, b in zip(x, y)] for x, y in zip(grid, base)]
    if not all(-64 <= v <= 64 for row in result for v in row):
        raise ValueError("Terrain exceeds ±64 m")
    return result


def encoded(data):
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False).encode()


def safe_name(name):
    if (
        not 1 <= len(name) <= 48
        or name != name.strip(" .")
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        or re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)", name)
    ):
        raise ValueError("Use a valid file name of 1–48 characters without leading/trailing spaces or dots.")
    return name


def child(folder, name):
    path = folder / name
    if path.is_symlink() or path.parent != folder:
        raise ValueError(f"Unexpected path in project: {name}")
    return path


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def write_set(outputs):
    previous = {}
    try:
        for path, data in outputs.items():
            previous[path] = path.read_bytes() if path.is_file() else None
            atomic_write(path, data)
    except OSError:
        for path, original in reversed(previous.items()):
            if original is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, original)
        raise


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Projects:
    def __init__(self, game, user):
        self.game = game
        self.user = user
        self.root = child(user, ".world-builder-mcp")
        self.library = asset_library(game)
        self.meshes = workshop_assets(user, self.library)
        self.stock = builtin_tiles(game)

    def folder(self, project):
        return child(child(self.user, project["kind"] + "s"), str(UUID(project["id"])))

    def read(self, uid, kind=None, revision=None):
        key = str(UUID(uid))
        directory = child(self.root, key)
        source = child(directory, "project.json")
        if not source.is_file():
            raise ValueError(f"Unknown MCP project {uid}. Use list_projects.")
        p = json.loads(source.read_text("utf-8"))
        safe_name(p["name"])
        if p["id"] != key or p["kind"] not in ("Tile", "World") or (kind and kind != p["kind"]):
            raise ValueError("Mismatched project ID or type.")
        if revision is not None and revision != p["revision"]:
            raise ValueError("Project was updated. Call inspect_project before editing again.")
        folder = self.folder(p)
        for filename, fingerprint in p["hashes"].items():
            path = child(folder, filename)
            if not path.is_file() or digest(path.read_bytes()) != fingerprint:
                raise ValueError(f"{filename} changed outside the bridge. Keeping the editor's version.")
        return p

    def summary(self, project):
        key = project["id"]
        result = {k: project[k] for k in ("id", "kind", "name", "revision")}
        if project["kind"] == "World":
            result.update(
                size=project["size"],
                placements=len(project["placements"]),
                preview=(self.root / key / "preview.html").as_uri(),
            )
        else:
            result.update(assets=len(project["assets"]), preview=(self.root / key / "map.png").as_uri())
        return result

    def projects(self):
        items = []
        for path in sorted(self.root.glob("*/project.json")):
            try:
                items.append(self.summary(self.read(path.parent.name)))
            except (ValueError, KeyError, OSError) as error:
                items.append({"id": path.parent.name, "error": str(error)})
        return items

    def new(self, name, kind):
        name = safe_name(name)
        directory = child(self.user, kind + "s")
        if any(f.stem.casefold() == name.casefold() for f in directory.glob(f"*/*.{kind.lower()}")):
            raise ValueError(f"A {kind.lower()} with this name already exists.")
        return {"kind": kind, "id": str(uuid4()), "name": name, "revision": 0}

    def save(self, p, files, views):
        folder = self.folder(p)
        directory = child(self.root, p["id"])
        if not p["revision"]:
            folder.parent.mkdir(exist_ok=True)
            directory.mkdir()
            folder.mkdir()
        else:
            self.read(p["id"], p["kind"], p["revision"])
            if set(p["hashes"]) != set(files):
                raise ValueError("Unexpected output names. Keeping the existing files.")
        p["hashes"] = {name: digest(data) for name, data in files.items()}
        p["revision"] += 1
        outputs = {child(folder, name): data for name, data in files.items()}
        outputs.update({child(directory, name): data for name, data in views.items()})
        outputs[child(directory, "project.json")] = json.dumps(
            p, separators=(",", ":"), allow_nan=False
        ).encode()
        write_set(outputs)
        return self.summary(p)

    def save_tile(self, p, assets, hills):
        key = p.setdefault("tile_uuid", str(uuid4()))
        grid = terrain(hills, [Rise(**r) for r in p.get("rises", [])])
        if "base_grid" in p:
            grid = add_grid(grid, p["base_grid"])
        data = compile_tile(key, assets, self.library, grid)
        image, overhang = tile_view(grid, assets, self.library, self.meshes)
        p.update(assets=[asdict(a) for a in assets], hills=[asdict(h) for h in hills])
        filename = p["name"] + ".tile"
        packs = {}
        for asset in assets:
            if mod := self.library[asset.asset_id].get("workshop"):
                packs[mod["localId"]] = mod
        info = {
            "type": "Tile",
            "version": 1,
            "name": filename,
            "localId": p["id"],
            "dependencies": list(packs.values()) or None,
        }
        return self.save(
            p,
            {
                filename: data,
                filename + ".export": data,
                key + ".png": png(image.resize((220, 150))),
                "description.json": encoded(info),
            },
            {"map.png": png(image), "overhang.png": png(overhang)},
        )

    def edit_tile(self, uid, revision, add, remove, hills):
        p = self.read(uid, "Tile", revision)
        indices = set(remove)
        if len(indices) != len(remove) or any(i < 0 or i >= len(p["assets"]) for i in indices):
            raise ValueError("Use distinct zero-based asset indices from inspect_project.")
        assets = [Asset(**a) for i, a in enumerate(p["assets"]) if i not in indices]
        if hills is None:
            hills = [Hill(**h) for h in p["hills"]]
        return self.save_tile(p, assets + add, hills)

    def refresh_preview(self, uid):
        """Rebuild shared planning images only, leaving native projects and revisions intact."""
        world = self.read(uid, "World")
        tiles = self.stock.copy()
        if any(v["tile_id"].startswith("linked:") for v in world.get("placements", [])):
            from native_scene import installed_tiles

            tiles.update(installed_tiles(self.game, self.user))
        placements = [Placement(**v) for v in world["placements"]]
        outputs = {}
        for item in placements:
            key = item.tile_id
            if key in tiles:
                continue
            tile = self.read(key, "Tile")
            if key != tile["id"]:
                raise ValueError("Use canonical tile IDs.")
            grid = terrain([Hill(**h) for h in tile["hills"]], [Rise(**r) for r in tile.get("rises", [])])
            if "base_grid" in tile:
                grid = add_grid(grid, tile["base_grid"])
            assets = [Asset(**a) for a in tile["assets"]]
            if any(a.asset_id not in self.library for a in assets):
                raise ValueError(f"Missing assets for {tile['name']}. Check installed packs.")
            image, layer = tile_view(grid, assets, self.library, self.meshes)
            folder = child(self.root, key)
            outputs[child(folder, "map.png")] = png(image)
            outputs[child(folder, "overhang.png")] = png(layer)
            tiles[key] = {"size": 1, "name": tile["name"], "overhang": True}
        page = preview(world["name"], world["size"], placements, tiles)
        outputs[child(child(self.root, world["id"]), "preview.html")] = page
        write_set(outputs)
        return self.summary(world)

    def save_world(self, p, changes):
        placements = {(v["x"], v["y"]): Placement(**v) for v in p.get("placements", [])}
        touched = set()
        for change in changes:
            key = (change.x, change.y)
            if key in touched:
                raise ValueError(f"Duplicate placement anchor {key}.")
            touched.add(key)
            if change.tile_id:
                placements[key] = change
            elif not placements.pop(key, None):
                raise ValueError(f"No tile anchored at {key}.")
        values = list(placements.values())
        tiles = self.stock.copy()
        if any(v.tile_id.startswith("linked:") for v in values):
            from native_scene import installed_tiles

            tiles.update(installed_tiles(self.game, self.user))
        for item in values:
            uid = item.tile_id
            if uid not in tiles:
                tile = self.read(uid, "Tile")
                if uid != tile["id"]:
                    raise ValueError("Use the canonical tile ID from list_projects.")
                tiles[uid] = {
                    "name": tile["name"],
                    "size": 1,
                    "overhang": (self.root / uid / "overhang.png").is_file(),
                    "path": f"$CONTENT_{uid}/{tile['name']}.tile",
                }
        size = p["size"]
        data = compile_world(size, values, tiles)
        if p.get("native_base"):
            data = merge_native(data, p["native_base"])
        dependencies = [
            {"localId": d["contentId"], "fileId": d.get("steamFileId", 0), "name": d["name"]}
            for d in data["dependencies"]
        ]
        name = p["name"]
        info = {
            "type": "World",
            "version": 0,
            "name": name,
            "localId": p["id"],
            "dependencies": dependencies or None,
        }
        image = world_view(size, values, tiles, self.root)
        p["placements"] = [asdict(v) for v in values]
        return self.save(
            p,
            {
                name + ".world": encoded(data),
                name + ".png": png(image.resize((310, 310))),
                "description.json": encoded(info),
            },
            {"preview.html": preview(name, size, values, tiles)},
        )


def merge_native(data, base):
    """Keep original cells, including partial multi-cell tiles and v2 metadata."""
    occupied = {(v["x"], v["y"]): v for v in base["cellData"] if v["path"]}
    for cell in data["cellData"]:
        key = cell["x"], cell["y"]
        if key in occupied:
            if cell["path"]:
                raise ValueError(f"Cell {key} already belongs to the imported world")
            cell.update(occupied[key])
    deps = {d["contentId"]: d for d in (base.get("dependencies") or []) + data["dependencies"]}
    return dict(base, cellData=data["cellData"], dependencies=list(deps.values()))
