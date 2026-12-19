"""Studio tools share the desktop project's atomic file and editor lock."""

import math
from dataclasses import asdict
from typing import Any

from mcp.server.mcpserver import Image

from models import Models
from studio import (
    Scene,
    Studio,
    summary,
    water_rectangle,
    members,
    assign_group,
    remove_objects,
    transform_group,
    instance_group,
    unlink_group,
    linked_indices,
)
from tile_format import WATER, Asset, Rise
from world_format import Placement, png


def register(tool, projects, page):
    studio = Studio(projects)
    models = Models(studio.db)

    @tool
    def studio_library(query: str = "", kind: str = "", offset: int = 0, limit: int = 30) -> dict[str, Any]:
        """Search Draft, MCP (recoverable recipe), World (installed), Tile, Asset or Part.
        Part includes Workshop blocks and parts from Fant and other mods for preview only.
        Use id as draft/source/tile ID. Use asset_id to place an Asset or Part."""

        def items():
            for v in studio.items():
                if not kind or v["kind"].casefold() == kind.casefold():
                    yield dict(v, categories=[v.get("source", ""), v["id"]])
            for v in studio.db.library.values():
                k = "Part" if v.get("reference") else "Asset"
                if not kind or k.casefold() == kind.casefold():
                    yield dict(v, kind=k)

        return page(items(), query, offset, limit)

    @tool
    def studio_create(name: str, source: str = "", size: int = 16, extract: bool = False) -> dict[str, Any]:
        """Create a .smworld draft. Omit source for an empty world, or supply a World, MCP or Tile id.
        Native tiles stay linked. For a standalone tile, extract=true copies only heights and known assets for editing, losing other native features. MCP recipes import as editable assets. No game files written."""
        return summary(studio.create(name, source, size, extract))

    @tool
    def studio_inspect(
        draft: str, offset: int = 0, limit: int = 30, query: str = "", paint: str = "", group: str = ""
    ) -> dict[str, Any]:
        """Get revision and indexed objects. Only editable objects accept changes. World z is absolute,
        asset.z is relative to ground for editing. Search by name or UUID and optional RGB paint hex. Index ranges include linked models."""
        d = studio.read(draft)
        scene = Scene(studio, d)
        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("Invalid page")
        linked = linked_indices(d)
        allowed = members(d, group) if group else None
        paths = {i: path for path, ids in d.get("groups", {}).items() for i in ids}
        rows = []
        total = 0
        for i, a in enumerate(scene.objects):
            if allowed is not None and i not in allowed:
                continue
            name = scene.db.library.get(a.asset_id, {}).get("name", "Unknown")
            if query.casefold() not in (name + " " + a.asset_id).casefold():
                continue
            if paint and paint.lstrip("#").lower() not in [
                v.lstrip("#")[:6].lower() for v in a.colors.values()
            ]:
                continue
            total += 1
            if not offset < total <= offset + limit:
                continue
            rows.append(
                dict(
                    index=i,
                    group=paths.get(i, ""),
                    name=name,
                    editable=i < scene.editable and i not in linked,
                    world_z=a.z,
                    asset=d["assets"][i] if i < scene.editable else asdict(a),
                )
            )
        return summary(d) | dict(
            total=total,
            objects=rows,
            tiles=d["tiles"],
            rises=d["rises"],
            warnings=scene.warnings,
        )

    @tool
    def studio_edit(
        draft: str,
        revision: int,
        add: list[Asset] | None = None,
        remove: list[int] | None = None,
        tiles: list[Placement] | None = None,
        rises: list[Rise] | None = None,
        group: str = "",
    ) -> dict[str, Any]:
        """Apply a live edit in world metres. Remove editable indices, then append assets (z relative to terrain).
        Optional group assigns appended objects to a collection path.
        No world-wide object cap. Drafts hold 1,048,576 assets or 192 MiB per cell. For export stay under both 18,000 assets and 1,206,000 bytes per cell.
        Optional tiles or rises REPLACE the draft's lists. Linked tiles use southwest cell x,y and CCW
        quarter-turns. Use plan_rail_route output for railway assets. Shapes are reference-only."""
        d = studio.read(draft, revision)
        drop = set(remove or [])
        if len(drop) != len(remove or []) or any(i < 0 or i >= len(d["assets"]) for i in drop):
            raise ValueError("Invalid editable object indices")
        remove_objects(d, drop)
        start = len(d["assets"])
        d["assets"].extend(asdict(a) for a in add or [])
        if group and add:
            assign_group(d, range(start, len(d["assets"])), group)
        if tiles is not None:
            d["tiles"] = [asdict(p) for p in tiles]
        if rises is not None:
            d["rises"] = [asdict(r) for r in rises]
        return summary(studio.save(d))

    @tool
    def studio_group(draft: str, revision: int, indices: list[int], group: str) -> dict[str, Any]:
        """Assign editable objects to a collection like Subway/Stations. Empty group ungroups them."""
        d = studio.read(draft, revision)
        assign_group(d, indices, group)
        return summary(studio.save(d))

    @tool
    def studio_transform_group(
        draft: str,
        revision: int,
        group: str,
        dx: float = 0,
        dy: float = 0,
        dz: float = 0,
        yaw: float = 0,
        destination: str | None = None,
        duplicate: bool = False,
    ) -> dict[str, Any]:
        """Rotate collection and descendants in degrees around the mean of object origins, then move
        in world metres. Destination renames or reparents. With duplicate=True give a new destination
        to copy instead. Terrain and linked tiles stay fixed. Check water and terrain after moves."""
        d = studio.read(draft, revision)
        count = transform_group(d, group, dx, dy, dz, yaw, destination, duplicate)
        return summary(studio.save(d)) | dict(affected=count)

    @tool
    def studio_history(draft: str, revision: int, redo: bool = False) -> dict[str, Any]:
        """Undo one saved draft edit or redo with redo=True. Does not change installed worlds."""
        return summary(studio.restore(draft, revision, redo))

    @tool
    def studio_instance(
        draft: str,
        revision: int,
        destination: str,
        source: str = "",
        dx: float = 0,
        dy: float = 0,
        dz: float = 0,
        yaw: float = 0,
        unlink: bool = False,
    ) -> dict[str, Any]:
        """Link a new collection to a source with offsets in metres and yaw in degrees.
        Source changes propagate on save. unlink=True makes an existing destination independent."""
        d = studio.read(draft, revision)
        if unlink:
            unlink_group(d, destination)
        else:
            instance_group(d, source, destination, dx, dy, dz, yaw)
        return summary(studio.save(d))

    @tool
    def studio_collection_clearance(
        draft: str,
        source: str,
        target: str,
        paint: str = "",
        margin: float = 0,
        vertical_gap: float = 0.1,
        limit: int = 100,
        matching_tops: bool = False,
        above_only: bool = False,
    ) -> dict[str, Any]:
        """Compare two collection paths using oriented visual bounds, optionally filtering target
        by RGB paint. For roads set vertical_gap to required headroom. Use above_only to ignore objects entirely below the target top. matching_tops filters to possible coplanar top faces within 2 mm."""
        from intersection import collection_clearance

        d = studio.read(draft)
        scene = Scene(studio, d)
        return collection_clearance(
            d, scene, models, source, target, paint, margin, vertical_gap, limit, matching_tops, above_only
        ) | {"revision": d["revision"], "warnings": scene.warnings}

    @tool
    def studio_water(
        draft: str,
        revision: int,
        x: float,
        y: float,
        width: float,
        length: float,
        surface: float,
        depth: float,
    ) -> dict[str, Any]:
        """Add a rectangular surface and gameplay WATER volumes from southwest x,y in metres.
        Surface is absolute z. Finish terrain first. Requires the native water asset (Movable Water).
        Remove returned editable indices before replacing a region. Avoid overlapping volumes."""
        d = studio.read(draft, revision)
        if WATER not in studio.db.library:
            raise ValueError(
                "Install Movable Water [WORKING] (Workshop 2560489685) for the native water surface."
            )
        start = len(d["assets"])
        d["assets"].extend(asdict(a) for a in water_rectangle(d, x, y, width, length, surface, depth))
        return summary(studio.save(d)) | dict(indices=list(range(start, len(d["assets"]))))

    @tool
    def studio_clearance(
        draft: str,
        subjects: list[int],
        obstacles: list[int],
        margin: float = 0,
        vertical_gap: float = 0.1,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Check two sets of studio_inspect indices, e.g. benches against road paint.
        Use the same set twice for internal conflicts. Conservative yaw-aligned visual boxes detect
        containment and surface contact. Negative overlap means closer than margin, in metres.
        Missing indices have no usable model. Inspect reported pairs with studio_render."""
        from intersection import clearance

        d = studio.read(draft)
        scene = Scene(studio, d)
        return clearance(scene, models, subjects, obstacles, margin, vertical_gap, limit) | dict(
            revision=d["revision"], warnings=scene.warnings
        )

    @tool
    def studio_render(
        draft: str,
        x: float = 0,
        y: float = 0,
        z: float = 0,
        distance: float = 300,
        azimuth: float = 0,
        elevation: float = 45,
        focus: int | None = None,
        collision: bool = False,
        grid: bool = False,
        clip_above: float | None = None,
        hide_ground: bool = False,
        group: str = "",
    ) -> Image:
        """Return a 1280x800 PNG of the draft. Orbit target x,y,z or focus on an object index.
        Angles in degrees, azimuth 0 looks north, 90 looks west. Elevation 90 is overhead.
        Supply group to isolate a collection and its children.
        Set clip_above to an absolute height in metres to hide geometry above it.
        Use hide_ground=True with clip_above=-1.1 to inspect tunnels.
        Collision view shows OBJ proxies in cyan, missing geometry in magenta and approximate part boxes in grey."""
        from viewport import Renderer

        if (
            not 0.1 <= distance <= 5000
            or (clip_above is not None and not -192 <= clip_above <= 600)
            or not -89 <= elevation <= 90
            or not all(map(math.isfinite, (x, y, z, azimuth)))
        ):
            raise ValueError("Invalid camera")
        d = studio.read(draft)
        scene = Scene(studio, d)
        visible = members(d, group) if group else None
        if focus is not None:
            if not 0 <= focus < len(scene.objects):
                raise ValueError("Invalid focus index")
            a = scene.objects[focus]
            x, y, z = a.x, a.y, a.z
        renderer = Renderer()
        try:
            renderer.upload(scene, models, collision, visible=visible)
            image = renderer.snapshot(
                (x, y, z),
                distance,
                azimuth,
                elevation,
                grid,
                focus if focus is not None else -1,
                clip_above,
                hide_ground,
            )
            return Image(data=png(image), format="png")
        finally:
            renderer.close()

    @tool
    def studio_intersections(
        draft: str, focus: int | None = None, limit: int = 100, tolerance: float = 0.015
    ) -> dict[str, Any]:
        """Find static surface intersections by object index. Uses OBJ collision meshes where available,
        otherwise visual meshes or bounds. Tolerance filters shallow bounding overlaps in metres.
        Touches and intentional intersections can be reported. No physics, containment or terrain test."""
        from intersection import intersections

        d = studio.read(draft)
        scene = Scene(studio, d)
        return intersections(scene, models, focus, limit, tolerance) | dict(
            revision=d["revision"], warnings=scene.warnings
        )

    @tool
    def studio_export(
        draft: str, revision: int, name: str, dry_run: bool = True, omit_references: bool = False
    ) -> dict[str, Any]:
        """Validate or export to a NEW native world. Use a unique name and dry_run=false to write.
        Generated cells allow up to 18,000 assets and 1,206,000 uncompressed asset bytes each. Review dense_cells at 10,000+ assets per cell. Linked tiles are preserved. Omit preview-only mod blocks/parts only with explicit user agreement."""
        return studio.export(studio.read(draft, revision), name, dry_run, omit_references)
