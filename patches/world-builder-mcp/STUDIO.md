# World Studio desktop preview

Open **World Builder MCP → Open World Studio** in Patch Manager 1.5.0 or later or launch the AppImage with `--world-mcp studio`. The original 1.4.0 release predates the editor. The Linux preview requires a working OpenGL 3.3 EGL driver. Save both paths and enable World Builder MCP first. No game process is needed.

For a source checkout, run this from the repository root.

```sh
uv run --project patches/world-builder-mcp python Patch-Manager/patch_manager.py world-mcp studio
```

## Projects and imports

**New draft** starts a continuous landscape. In **Projects**, double-click a draft to resume it. Opening an MCP recipe creates an independent editable copy, including the generated terrain heights. A recipe represents the MCP's last saved state. Manual changes made later in the game's editor are only present in the native world.

**World** entries come from installed profile and Workshop world folders. They preserve the original cells, partial tile layouts, dependencies and world metadata. Missing tiles are reported in the status bar and prevent export. Restore the dependencies and import again. The preview draws terrain heights and terrain assets. Clutter, paint layers, scripts, water, triggers and other gameplay content may be invisible.

**Tiles** lists game, Survival, local Tile Editor and installed Workshop tiles. Import as a draft, link a tile at the camera target's cell, or **Extract editable copy**. Linked tiles occupy their original footprint. Add generated terrain and assets in vacant cells. Extraction copies just the heights and recognized terrain assets into editable cells, omitting other tile data. Use linked tiles to preserve original content. The reader supports tile layouts 5, 6, 9, 11, 12, 13 and 15, and square v1/v2 worlds with 4, 8, 16, 20 or 32 cells per side.

Studio saves JSON drafts under `User_<ID>/.world-builder-mcp/studio/<id>.smworld`. Keep a backup of this folder. Drafts reference installed models and tiles by ID. Keep their packs installed. Changes save automatically without undo. **Export world** requires a new name and generates native files only when requested. Restart the game's World Builder before opening the exported copy.

## Large builds in World Builder MCP 0.2.1

Studio no longer imposes a world-wide object count. Every cell of a 32 × 32 world can be generated, including all 1,024 cells in a single export. An object's pivot determines its cell. A draft can hold up to 1,048,576 editable terrain assets or 192 MiB of uncompressed asset records per 64 m cell, whichever comes first.

**Native exports have a smaller compatibility budget.** Each generated cell allows up to 18,000 assets and 1,206,000 uncompressed asset bytes. Paint slots increase record size, so a complex cell can reach the byte limit earlier. If validation fails, spread objects into neighboring cells or simplify repeated details. Linked native tiles stay unchanged and are outside the generated-cell checks.

In isolated Scrap Mechanic 0.7.3.776 tests, World Builder loaded and saved a 32 × 32 world with 1,048,576 rocks spread across 1,024 tiles. A single cell with 18,000 rocks loaded cleanly. At 20,000 the game reported missing assets, and a million in one cell crashed World Builder. Tile Editor separately saved 100,000 in one cell. These tests establish a working range for the test asset. The exact engine maximum is unknown.

Use `studio_export` with `dry_run=true` to check `busiest_cell` and `dense_cells`. Studio flags cells at 10,000 assets because the native Tile Editor displays a red 10,000+ indicator. Spread detailed structures across cells where possible. Complex models, collision meshes, overlap checks and multiple loaded cells can exhaust memory or stall the editor well below the count limit. Save backups before stress testing. A successful export does not guarantee a playable frame rate.

## Editing and inspection

- Drag to orbit, right-drag or Shift-drag to pan and scroll to zoom. Double-click an object to focus. Use **Top view**, **Grid** and **Frame scene** to orient yourself.
- Choose **Terrain assets** and search by name or Workshop pack. Double-click to place a model at the centre target. Click an editable object to set X, Y, height above terrain and yaw, then click **Apply**. All distances are in metres.
- **Mod parts** searches installed Blocks and Parts and Custom Game shape sets, including both Fant versions. These are static references. A block is one 25 cm cube before scaling. Parts use their authored pivot. Animated models use a static pose. Missing models use approximate boxes or magenta markers. Studio never writes a part UUID into a terrain asset record. Export requires removing references or explicitly agreeing to omit them. Terrain packs such as Lord Pain's railway assets export directly with their dependencies.
- **Collision** shows supported OBJ proxies in cyan. **Check overlaps** highlights up to 200 surface intersections in red. Click a result to focus the first object. The checker uses visual geometry or approximate part boxes when a collision mesh is unavailable. Intentional joins and touching surfaces may appear. A fully enclosed object, terrain penetration or a moving train can still cause problems. This is a static geometry check.
- Visuals use flat shading and available paint slots. Textures, lighting, animated parts and the game's physics are outside the preview. Restart Studio and your MCP client after installing new packs.

## Working with agents

Restart the MCP client after updating the manager. The existing `world-builder-mcp` registration works when it launches the updated checkout or 1.5.0 AppImage. Ask the agent to use the **studio tools**. The older tile and world tools still write native files directly.

| Tool | Action |
| --- | --- |
| `studio_library` | Find Draft, MCP, World, Tile, Asset or Part entries by name, pack or ID. |
| `studio_create` | Start empty or import a source. For tiles, `extract=true` requests an editable, lossy copy. |
| `studio_inspect` | Read the revision, object indices, heights, editable flags and warnings. Filter by name or UUID and optional RGB paint such as `52565b`. |
| `studio_edit` | Submit a revision-checked batch of changes. Use the output of `plan_rail_route` for track placement. Optional rise and linked tile lists replace the previous lists. |
| `studio_render` | Return a PNG from a camera target or focused object. Works without the desktop window. |
| `studio_intersections` | Get object pairs and geometry coverage. Use `focus` for a specific object's neighbourhood. |
| `studio_clearance` | Compare two sets of object indices using oriented visual bounds. Detect objects resting on a road, contained objects and tight gaps. |
| `studio_water` | Add a level rectangular water surface and matching gameplay volumes across cell boundaries. |
| `studio_export` | Validate by default. Use `dry_run=false` and a new name to write a world. |

Open the same draft in the desktop app to see changes within a few seconds. Object indices may shift after edits. Inspect again before submitting another revision.

Try asking the agent to do this.

> Find my latest Studio draft. Render the station from above and from track level. Check the station platform for overlaps with the railway. Show me the images and a list of suggested adjustments before editing anything.


## Checking a street

Find the asphalt with `studio_inspect(paint="52565b")` if that is the paint used on your roads. Collect the indices across all result pages. Query benches and shelters by name. Pass their indices as `subjects` and the road indices as `obstacles` to `studio_clearance`. The default vertical gap includes objects up to 10 cm above the surface. Set `margin` for additional horizontal clearance. To check roof panels against each other, pass the same list twice.

The reported overlap is the distance along the least overlapping separating axis in metres. A negative value indicates a gap smaller than the requested margin. Check `missing` and `limited` before treating a report as complete. The boxes include overhangs and empty space. Use `studio_render` with the reported index as `focus` to inspect each candidate.

## Water

Install the Movable Water [WORKING] terrain pack (Workshop 2560489685) and finish shaping the riverbed first. For example, `studio_water` with `x=-64, y=72, width=128, length=44, surface=-2.18, depth=2.32` spans two cells. The southwest corner and surface level use world metres. Each returned asset stores its centre relative to the ground. Recreate the water after changing terrain heights. Avoid overlapping volumes and keep generated water tiles unrotated.

The preview uses a flat blue tint. The tile writer pairs each marked surface with a WATER node for game modes that load WaterManager. Placing a plain water mesh alone creates only the visual surface. Keep native tiles linked or use the MCP recipe to retain water volumes. Extracting a native tile omits gameplay nodes.
