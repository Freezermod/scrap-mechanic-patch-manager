# World Builder MCP 0.4.0 preview

This local stdio server combines Tile Editor and World Builder tools. It writes native projects for Scrap Mechanic 0.7.3.776. You can build a map without launching either editor. The existing Scrap Mechanics MCP, its bridge part and its world mod are independent.

## World Studio

See the [desktop and agent guide](STUDIO.md) for interactive 3D previews, native world and tile imports, Workshop models and draft export. Patch Manager 1.7.0 includes the redesigned Qt interface, collections, linked copies, undo and redo, cutaways, flight controls and incremental preview updates.

## Start in Patch Manager

1. Set the game installation and the profile's `User_<Steam ID>` folder. Enable **World Builder MCP (preview)**.
2. Select **Copy setup → Codex** or **Copy setup → Claude Code** in Patch Manager 1.4.0 or later. Run the copied command in a terminal and restart your client. The source checkout uses `uv`. The AppImage includes the dependencies.
3. For another MCP client, use the absolute path to the manager AppImage as the command and `["--world-mcp"]` as the arguments. It reads Patch Manager's saved paths at startup. Restart the client when switching profiles.

Try asking the agent to do this.

> Create a new 4 × 4 world called Autumn Hollow. Search the game assets for oak trees and rocks. Create a 64 m tile with a low hill, orange oaks around its edge and a boulder on top. Place four copies in the middle with different rotations. Show me the live plan.

Choose **Open live plan…** in Patch Manager or open the returned preview link. The local top-down diagram refreshes every three seconds. Where available, it draws Workshop footprints using local OBJ collision meshes, including up to 64 m across tile boundaries. Other assets appear as circles with a line indicating yaw. Tan cells stand for stock tiles. Choose **2×** or **4×** to zoom toward the centre. Use `refresh_preview` to update older plans. The preview shows approximate placement and does not check for collisions.

**World Builder caches its 3D view.** Finish or save manual work before asking for MCP edits. Restart World Builder after a batch and open the world by name to see the latest 3D result. Reopening the world within one session can still show stale content. Saving a stale view can undo MCP changes. You can open the generated tiles in Tile Editor for manual finishing.

## Tool reference

| Tool | Use |
| --- | --- |
| `search_assets` | Search visible game, Survival and installed terrain assets by name, Workshop pack, category or UUID. Returns paint slots and defaults. |
| `measure_assets` | Read transformed collision bounds for up to 128 assets. A missing or unsupported mesh gives a null result. |
| `plan_rail_route` | Lay out level 5u straight and wide curve pieces from Terrain Assets by Lord Pain. |
| `create_landscape` | Validate or create a new world with generated tiles, continuous terrain and optional stock surroundings. |
| `refresh_preview` | Regenerate the live plan and shared tile previews without editing native files or revisions. |
| `search_stock_tiles` | Search built-in Creative tiles and their side lengths in cells. |
| `list_projects` | Find MCP-created tile and world IDs, revisions and preview links for this profile. |
| `inspect_project` | Read the terrain, asset list or world placements before editing. |
| `create_tile` | Supply a name, assets and optional hills. Returns the tile ID. |
| `edit_tile` | Remove zero-based indices, add assets or replace the hill list. All uses share the tile. |
| `create_world` | Supply a name, placements and a side length of 4, 8, 16, 20 or 32 cells. |
| `edit_world` | Set, rotate or replace a tile at an anchor. An empty `tile_id` clears the tile at its anchor. |

For `create_tile` and `edit_tile`, asset coordinates are in metres, from 0 to 64 along each axis starting at the southwest corner. Height `z` is relative to the sampled ground. Angles are in degrees. Scale is a three-element list, with 1 for normal size. Colors map slot names to RGB or RGBA hex. Hills use `x`, `y`, `radius` and signed `height` in metres. Local hills leave the tile edge at its base elevation. A generated tile supports up to 18,000 assets, 1,206,000 uncompressed asset bytes and 128 local hills. Studio drafts can hold more objects while you arrange them.

World placements take `tile_id`, integer `x` and `y`, and `rotation` in counterclockwise quarter turns from 0 to 3. Anchor the southwest cell of each tile. A 4 × 4 world runs from -2 through 1 on both axes. Each cell is 64 m. Empty cells are grass. Each batch must fit within the map with no overlapping tile footprints.

## Working across tile boundaries

Use `create_landscape` to lay out assets in metres from the centre of the world. For a size of 8 cells, each coordinate runs from −256 inclusive to 256 exclusive. Use `measure_assets` with the origin at zero to find an asset’s pivot offset, then supply the desired XYZ position, angles and scale. Measurements use the collision mesh before adding terrain elevation. Visible models can differ.

Each entry in `rises` takes world-space `x`, `y`, `radius`, signed `height` and an optional `flat_radius`. The plateau tapers smoothly to zero at the outer radius. Shared edges use the same samples. Each generated tile stores its portion of the surface, so keep adjacent tiles in their original positions and orientations. Ordinary tile edits preserve this base. The optional `follow_ground` array takes zero-based indices of upright assets with OBJ meshes. It tilts rigid pieces to approximate the slope. Short pavement sections work best. Review transitions, especially on steep ground.

For a railway, start with `plan_rail_route`. Headings are degrees counterclockwise from east. Each number gives a length in metres. Each `"left"` or `"right"` gives a wide 45° curve. For example, use `[32,"left","left",32,"left","left",32,"left","left",32,"left","left"]` with `closed=true`. The planner checks position and heading, and compares rail-top vertices at the joins when it recognises the installed meshes. A null `max_join_gap_m` means this mesh check was unavailable. Pass the returned assets into `create_landscape` on level ground. Review any indices in `rails_on_uneven_ground`. This samples supported track meshes against generated terrain and cannot predict vehicle clearances or derailments.

Leave `dry_run=true` to validate without writing files. To create the map, send the same inputs with `dry_run=false`. Each occupied or raised cell becomes a new tile. A batch supports all cells in the world and 128 rises. There is no separate object count limit across tiles. Inspect `dense_cells` and `busiest_cell` before exporting [large builds](STUDIO.md#large-builds-in-world-builder-mcp-021). All native projects are staged before installation. Give each landscape a new name with room for a tile coordinate suffix.

## Files and limits

The bridge creates new content under `Tiles/` and `Worlds/` in the selected profile. It keeps editable project data and previews in `.world-builder-mcp/`. Back up all three together. Disabling removes the activation marker and preserves the content. The server checks activation on every call.

The server scans the profile's `Mods/` folder for installed Terrain Assets packs at startup. Restart the MCP client after installing a pack. Tiles record their pack dependencies, so keep the packs installed when using those tiles. The bridge does not download Workshop items or import ready-made Workshop tiles and worlds.

Edits require the last reported revision. If another tool writes the native files, the bridge refuses to overwrite them. Use **Save As** in the editor to work on a manual copy while keeping the MCP project editable. This preview supports its own projects and stock Creative tile placements. It does not import arbitrary saves or existing hand-built projects.

## Source checkout

From the repository root, with the patch enabled, run the server using the manager's saved paths.

```sh
uv run --project patches/world-builder-mcp python Patch-Manager/patch_manager.py world-mcp
```

You can also pass `--game` and `--user-data` after `world-mcp`. To run the tests, change to this directory and run `uv run python -m unittest`. Tests generate disposable fixtures.
