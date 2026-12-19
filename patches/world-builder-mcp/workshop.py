"""Studio-only reference models for installed mod parts. Never put shape IDs in TILE records."""

import json
from uuid import UUID
from functools import lru_cache
import pyjson5
from tile_format import mod_path


def read(file):
    if file.stat().st_size > 16_000_000:
        raise ValueError("Oversized shape set")
    return pyjson5.decode(file.read_text("utf-8-sig"))


@lru_cache(maxsize=2)
def parts(user):
    result = {}
    errors = []
    for description in sorted((user / "Mods").glob("*/description.json")):
        folder = description.parent
        if folder.is_symlink() or description.is_symlink():
            continue
        try:
            info = json.loads(description.read_text("utf-8-sig"))
            if info.get("type") not in ("Blocks and Parts", "Custom Game"):
                continue
            mod = str(UUID(info["localId"]))
            base = folder / "Objects/Database"
            index = next(
                (base / f for f in ("shapesets.shapedb", "shapesets.json") if (base / f).is_file()), None
            )
            if not index:
                continue
            entries = read(index)["shapeSetList"]
            try:
                names = read(folder / "Gui/Language/English/inventoryDescriptions.json")
            except (OSError, ValueError, pyjson5.Json5Exception):
                names = {}
            for ref in entries:
                if not isinstance(ref, str) or not ref.startswith(("$MOD_DATA/", "$CONTENT_DATA/")):
                    continue
                try:
                    data = read(mod_path(folder, ref))
                    for group in ("partList", "blockList"):
                        for item in data.get(group, []):
                            if "uuid" not in item:
                                continue
                            uid = str(UUID(item["uuid"]))
                            key = "shape:" + mod + ":" + uid
                            name = names.get(uid, {}).get("title") or item.get("name", uid)
                            color = item.get("color", "cccccc")
                            if not isinstance(color, str) or len(color) != 6:
                                color = "cccccc"
                            try:
                                int(color, 16)
                            except ValueError:
                                color = "cccccc"
                            entry = dict(
                                asset_id=key,
                                name=name,
                                categories=[info["name"], item.get("name", "")],
                                colors={"paint": color + "ff"},
                                reference=True,
                                source=info["name"],
                                shape_id=uid,
                                block=group == "blockList",
                            )
                            result[key] = (entry, item, folder)
                except (ValueError, OSError, KeyError, AttributeError, TypeError, pyjson5.Json5Exception):
                    errors.append(ref)
        except (ValueError, OSError, KeyError, AttributeError, TypeError, pyjson5.Json5Exception):
            errors.append(folder.name)
    return result, errors
