# World Studio desktop preview

Open **World Builder MCP → Open World Studio** in Patch Manager 1.5.0 or later or launch the AppImage with `--world-mcp studio`. The original 1.4.0 release predates the editor. The Linux preview requires a working OpenGL 3.3 EGL driver. Save both paths and enable World Builder MCP first. No game process is needed.

For a source checkout, run this from the repository root.

```sh
uv run --project patches/world-builder-mcp python Patch-Manager/patch_manager.py world-mcp studio
```

Browse the library on the left. Press **Ctrl+F** to search by name, pack or ID. The toolbar holds draft, history and camera controls. **Cutaway** reveals the height selector when enabled. Press **F1** for viewport controls.

Select a model in the 3D view to see its coordinates and editing tools on the right. Below the selection, use **Collections** to group models or change visibility. Open **Checks** to check overlaps or compare collections.

Click the 3D view to fly with **WASD** or **ZQSD**. Forward and backward follow the viewing direction. Use **E** to climb, **C** to descend and **Shift** to move faster. Drag with the middle mouse button to look around from a fixed position. Left drag orbits, right drag pans and the wheel zooms. Double-click an object to focus.

**Cutaway** hides terrain and clips objects above the chosen world height. Start at −1.1 m to look below street level. Picking follows the visible surfaces. Switching projects resets the cutaway. The MCP equivalent is `studio_render(clip_above=-1.1, hide_ground=True, ...)`. Both options only affect the preview.

Asset origins can be placed from −128 to +512 m relative to local ground. High placements are experimental. Check tall buildings in the game after export. Separate roof caps from cores and keep street markings clear of pavements. Surfaces at the same height can flicker even with the preview's logarithmic depth buffer.

## Collections

Ctrl-click editable models to select several, then click **Group**. Enter a path such as `Subway/Stations/42 St`, or leave it blank to ungroup. Each object belongs to at most one path. Parents include every descendant. Double-click a collection to frame its object origins. Uncheck a branch to hide it, use **Solo** to isolate it, or **Show all** to clear visibility filters. A hidden parent hides all children. Solo overrides checkboxes. Visibility affects preview and picking only. Overlap checks and export include all objects.

**Transform** moves, rotates, renames or duplicates a selected branch. Rotation uses the mean of the object origins. Translation is in world metres, preserving absolute heights across slopes. Terrain and linked tiles stay fixed. Water must still fit within its original cell dimensions and remain unrotated. Make a backup before bulk changes. The draft saves immediately.

Collections belong to the `.smworld` draft. Native export flattens them. The MCP exposes collection counts and per-object paths through `studio_inspect`. Pass `group` to filter `studio_inspect`, isolate `studio_render`, or assign additions in `studio_edit`. Use `studio_group` to move existing indices between collections and `studio_transform_group` to transform a whole branch. Read the latest revision before each edit.

**Linked copies** use Transform → Duplicate into new path → Link new copy to source. Set the offset and angle and provide a unique path. Edits to the source update all its copies on save. Transform the root of a copy to adjust its relative placement, or choose Make independent to edit its contents. Copies follow the mean of the current source object origins. Nested links are unsupported. Keep at least one object in the source while linked. A linked copy is expanded into ordinary objects for native export. Index numbers can change after saving a draft with instances.

**Compare collections** checks two branches using yaw-aligned visual bounds. Use the same branch twice for internal checks. Matching top heights filters to possible coplanar top faces within 2 mm. This is a warning about bounding boxes, not a mesh-level proof. For roads use the asphalt paint in Obstacle paint, set the vertical gap to vehicle height and select Only objects protruding above obstacles. Turn on Recheck on each draft edit to repeat this check while working. The watch lasts until the comparison is changed, a full overlap check runs or another project opens.

The MCP tools are `studio_instance`, `studio_history` and `studio_collection_clearance`. Use the current draft revision for changes. Reconnect the MCP after updating its source.

## Projects and imports

**New draft** starts a continuous landscape. In **Projects**, double-click a draft to resume it. Opening an MCP recipe creates an independent editable copy, including the generated terrain heights. A recipe represents the MCP's last saved state. Manual changes made later in the game's editor are only present in the native world.

**World** entries come from installed profile and Workshop world folders. They preserve the original cells, partial tile layouts, dependencies and world metadata. Missing tiles are reported in the status bar and prevent export. Restore the dependencies and import again. The preview draws terrain heights and terrain assets. Clutter, paint layers, scripts, water, triggers and other gameplay content may be invisible.

**Tiles** lists game, Survival, local Tile Editor and installed Workshop tiles. Import as a draft, link a tile at the camera target's cell, or **Extract editable copy**. Linked tiles occupy their original footprint. Add generated terrain and assets in vacant cells. Extraction copies just the heights and recognized terrain assets into editable cells, omitting other tile data. Use linked tiles to preserve original content. The reader supports tile layouts 5, 6, 9, 11, 12, 13 and 15, and square v1/v2 worlds with 4, 8, 16, 20 or 32 cells per side.

Studio saves JSON drafts under `User_<ID>/.world-builder-mcp/studio/<id>.smworld`. Keep a backup of this folder. Drafts reference installed models and tiles by ID. Keep their packs installed. Changes save automatically. Undo and Redo use up to 20 previous local draft revisions. History stays in a separate project history directory and does not travel with a shared draft. Restoring a revision creates a fresh revision number. The installed world changes only at export. **Export world** requires a new name and generates native files only when requested. Restart the game's World Builder before opening the exported copy.

## Large builds in World Builder MCP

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
