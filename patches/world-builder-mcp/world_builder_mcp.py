"""Enable or serve local tools for Scrap Mechanic Tile Editor and World Builder."""

import argparse
import json
from functools import wraps
from pathlib import Path
from typing import Any


def configure(game, user, action):
    root = user / ".world-builder-mcp"
    marker = root / "enabled"
    if not user.is_dir() or root.is_symlink() or marker.is_symlink():
        raise ValueError("Select a valid Scrap Mechanic profile directory.")
    if action == "enable":
        if not (game / "Data/Terrain/Database/assetsets.json").is_file():
            raise ValueError("Choose the Scrap Mechanic installation containing Data/Terrain.")
        root.mkdir(exist_ok=True)
        marker.touch()
    elif action == "disable":
        marker.unlink(missing_ok=True)
    return {"enabled": marker.is_file()}


def make_server(game, user):
    from filelock import FileLock
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    from landscape import landscape, rail_route
    from projects import Projects
    from tile_format import Asset, Hill, Rise
    from world_format import Placement, measure

    if not configure(game, user, "status")["enabled"]:
        raise ValueError("Enable World Builder MCP for this profile in Patch Manager first.")
    projects = Projects(game, user)
    server = MCPServer("Scrap Mechanic Tile Editor and World Builder")
    lock = FileLock(projects.root / "editor.lock", timeout=5)

    def tool(function):
        @wraps(function)
        def invoke(*args, **kwargs):
            try:
                with lock:
                    if not configure(game, user, "status")["enabled"]:
                        raise ValueError("World Builder MCP has been disabled.")
                    return function(*args, **kwargs)
            except (ValueError, OSError) as error:
                raise ToolError(str(error)) from error

        return server.tool()(invoke)

    def page(items, query, offset, limit):
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("Use a nonnegative offset and a limit of 1–100.")
        matches = [
            v
            for v in items
            if query.casefold()
            in " ".join(
                (v["name"], v.get("asset_id", v.get("tile_id", "")), *v.get("categories", []))
            ).casefold()
        ]
        return {"total": len(matches), "items": matches[offset : offset + limit]}

    @tool
    def search_assets(query: str = "", offset: int = 0, limit: int = 30) -> dict[str, Any]:
        """Find terrain assets by name, installed Workshop pack, category or UUID. Returns asset_id and paint slots."""
        return page(projects.library.values(), query, offset, limit)

    @tool
    def search_stock_tiles(query: str = "", offset: int = 0, limit: int = 30) -> dict[str, Any]:
        """Find built-in Creative tiles, tile_id and size in cells. For MCP tiles use list_projects."""
        return page(projects.stock.values(), query, offset, limit)

    @tool
    def list_projects() -> list[dict[str, Any]]:
        """List this profile's MCP tiles and worlds, their IDs, preview links and revisions."""
        return projects.projects()

    @tool
    def inspect_project(project_id: str) -> dict[str, Any]:
        """Read the current revision and all assets, hills or world placements before editing."""
        project = projects.read(project_id)
        return {
            **projects.summary(project),
            **{k: project[k] for k in ("assets", "hills", "rises", "placements") if k in project},
        }

    @tool
    def create_tile(name: str, assets: list[Asset], hills: list[Hill] | None = None) -> dict[str, Any]:
        """Create a 64 m square grass tile. Use search_assets IDs. Coordinates x/y are 0–64 m
        from the southwest corner. z is an offset above terrain. yaw, pitch and roll are degrees.
        Scale is [x,y,z] in editor units. Colors map paint slots to RGB or RGBA hex.
        Studio exports up to 18,000 assets or 1,206,000 uncompressed asset bytes per cell, whichever comes first.
        Optional hills have x, y, radius and signed height in metres. Empty assets are allowed.
        The returned id is a tile_id for world placement. Restart editors to see file changes.
        """
        return projects.save_tile(projects.new(name, "Tile"), assets, hills or [])

    @tool
    def edit_tile(
        tile_id: str,
        revision: int,
        add: list[Asset] | None = None,
        remove: list[int] | None = None,
        hills: list[Hill] | None = None,
    ) -> dict[str, Any]:
        """Remove zero-based indices from inspect_project, then append assets as in create_tile.
        Omit hills to keep terrain or supply the full replacement list. Affects all uses of this tile.
        Do not save an older open editor view over the result.
        """
        return projects.edit_tile(tile_id, revision, add or [], remove or [], hills)

    @tool
    def create_world(name: str, placements: list[Placement], size: int = 16) -> dict[str, Any]:
        """Create a World Builder map, size 4, 8, 16, 20 or 32. Use MCP or stock tile IDs.
        x/y anchor the southwest cell, from -size/2 to size/2-1. Rotation is 0–3 CCW quarter turns.
        Empty cells are grass. Open preview in a browser for live edits. Restart World Builder for 3D.
        """
        project = projects.new(name, "World")
        project["size"] = size
        return projects.save_world(project, placements)

    @tool
    def edit_world(world_id: str, revision: int, changes: list[Placement]) -> dict[str, Any]:
        """Set or replace tiles by their anchor as in create_world. An empty tile_id clears that
        anchor. Other placements stay in place. The whole batch must fit with no overlaps.
        """
        return projects.save_world(projects.read(world_id, "World", revision), changes)

    @tool
    def refresh_preview(world_id: str) -> dict[str, Any]:
        """Refresh a world's live plan and shared tile previews without saving native files.
        Useful after preview upgrades. Requires all referenced MCP assets to be available.
        """
        return projects.refresh_preview(world_id)

    @tool
    def measure_assets(assets: list[Asset]) -> list[dict[str, Any]]:
        """Get transformed collision bounds in metres for up to 128 Workshop assets.
        Use (0,0,0) to see pivot offsets. Returns min/max XYZ before terrain elevation,
        or null when no supported OBJ mesh is available.
        """
        return measure(assets, projects.library, projects.meshes)

    @tool
    def plan_rail_route(
        x: float, y: float, heading: float, steps: list[float | str], closed: bool = False
    ) -> dict[str, Any]:
        """Plan level Lord Pain 5u track from centreline x,y (m). Heading 0 east, 90 north.
        Steps are straight lengths in metres or "left"/"right" for wide 45 degree bends.
        Returns world-space assets for create_landscape. closed checks position and heading.
        max_join_gap_m checks the installed collision meshes when available. No files written.
        """
        return rail_route(projects.library, x, y, heading, steps, closed, projects.meshes)

    @tool
    def create_landscape(
        name: str,
        size: int,
        assets: list[Asset],
        rises: list[Rise] | None = None,
        stock: list[Placement] | None = None,
        dry_run: bool = True,
        follow_ground: list[int] | None = None,
    ) -> dict[str, Any]:
        """Build a NEW world from world-space assets, smooth hills and optional stock placements.
        Size 4/8/16/20/32 cells. Coordinates in metres from map centre, z relative to ground.
        Each rise has x,y,radius,height and optional flat_radius for a plateau. Stock placements
        use cell coordinates. follow_ground fits zero-based indices of upright OBJ path pieces
        to slopes. Check rails_on_uneven_ground for possible clearance issues. All cells can be generated with up to 18,000 assets and 1,206,000 uncompressed asset bytes each. Review dense_cells at 10,000+ assets per cell. Validates only unless dry_run=false.
        """
        return landscape(projects, name, size, assets, rises or [], stock or [], dry_run, follow_ground or [])

    # The 1.4 AppImage can update the bridge separately from its Python runtime.
    # Keep the original tile tools available until the manager is upgraded.
    from importlib.util import find_spec

    if all(find_spec(module) for module in ("numpy", "assimp_py", "pyjson5", "moderngl", "fcl")):
        from studio_tools import register

        register(tool, projects, page)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path)
    parser.add_argument("--user-data", required=True, type=Path)
    parser.add_argument("action", choices=("serve", "enable", "disable", "status", "studio"))
    args = parser.parse_args()
    game, user = args.game.expanduser().resolve(), args.user_data.expanduser().resolve()
    try:
        if args.action == "studio":
            from desktop import launch

            if not configure(game, user, "status")["enabled"]:
                raise ValueError("Enable World Builder MCP first.")
            return launch(game, user)
        if args.action == "serve":
            make_server(game, user).run()
        else:
            print(json.dumps(configure(game, user, args.action)))
    except (ValueError, OSError) as error:
        parser.exit(1, f"World Builder MCP: {error}\n")


if __name__ == "__main__":
    main()
