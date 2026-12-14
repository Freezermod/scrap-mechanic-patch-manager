# Scrap Mechanics MCP

Scrap Mechanics MCP edits creations in the live game through a numbered bridge part. Save the result through Scrap Mechanic's lift when you are ready to make a blueprint.

## Start the MCP server

In Patch Manager 1.4.0 or later, save the user data path and choose **Copy setup → Codex** or **Copy setup → Claude Code** on the **Scrap Mechanics MCP** row. Run the command in a terminal, then restart your client. The command uses the saved profile at startup.

For manual setup, use the absolute path to your Scrap Mechanic `User_<Steam ID>` directory.

```sh
uv run --project /path/to/Scrap-Mechanics-MCP /path/to/Scrap-Mechanics-MCP/scrap_mechanics_mcp.py --user-data "/path/to/User_<Steam ID>" serve
```

Configure your MCP client to start that command over stdio. Restart the client after updating the MCP server so it sees the current tool list.

## Select a live creation

1. Enable **Scrap Mechanics MCP** in Patch Manager and enable **Scrap Mechanic MCP** in the world's mod list. Close the game before changing installation state.
2. Attach an **MCP Bridge** directly to the creation. The game assigns a free number and saves it with the part. Press **Use** (**E** by default) to enter an optional name, such as `Main Memory`. Spaces within the name are preserved. A copied bridge gets a free number if its saved number is already in use.
3. Tell the agent which bridge name or number to use. `live_session` lists loaded bridge names, numbers, and session tokens. If a name matches multiple bridges, select by number. `live_bodies` lists the bodies of that creation, including bodies connected by joints. Use `live_inspect_body` to get part IDs, controller states, wiring, paint colors, and positions.
4. Use `live_wire`, `live_paint`, `live_place`, or `live_remove` to edit that creation. Placement uses body-local grid coordinates. Removing a structural part can split a creation, so inspect again afterward.

## Build a block layout

Send up to 256 block records to `live_place_blocks` in any order. Each record takes a `shape_uuid`, a `position` at the minimum corner, and an optional `size`. The default size is one grid cell on each axis. Use the `grid_bounds` from `live_inspect_body` to find faces you can build on. The maximum coordinate of a bound is exclusive.

The bridge places blocks outward from the selected body using shared faces. It preserves the coordinates and builds each disconnected group as its own creation. A group placed beside a dynamic body can fall or move under normal physics. The response gives the attached blocks and separate groups, with each block's one-based index in your original list. Scrap Mechanic can merge adjacent blocks of the same material into one shape, so several indices can refer to the same shape. Overlapping blocks are rejected before placement. If any indices come back as `unconfirmed`, inspect the creation before retrying those blocks. A single block placed with `live_place` reports whether it attached as well.

## Edit parts and wiring in a batch

`live_edit_batch` takes up to 2,048 ordered operations, including up to 256 part placements. A `place_part` operation declares a temporary `name`. Later `wire`, `paint`, and `set_gate_mode` operations can reference that name. For existing parts use a `body_id` and a `shape_id` when painting, or a `body_id` and an `interactable_id` when wiring or setting the mode.

Use `dry_run: true` to check names, placement overlaps, and references before editing the world. The game checks physical attachment, interactability, and connection rules during execution. Each result has the one-based operation index and an `ok` flag. Successful placements return live identifiers to use when retrying an operation in a later batch.

`live_set_gate_mode` changes a vanilla gate to AND, OR, XOR, NAND, NOR, or XNOR in place. Inspect a gate's `interactable.settings.mode` to read it back. Inspect also shows input and output types and connection limits for loaded interactables. Set both the game and profile paths in Patch Manager and enable Scrap Mechanics MCP to install native gate support on 0.7.3.776.

Game tools use live body and part IDs. Restarting the world invalidates the previous bridge token. Leave the bridge on the creation while editing, then remove it by hand before saving if you want a blueprint without the bridge part. The saved-blueprint tools are read-only.

Disabling Scrap Mechanics MCP in Patch Manager removes the mod from the profile's Mods folder. Re-enable it before opening a save that contains an MCP Bridge.

The mod manifest's `version` is Scrap Mechanic's content format version. Keep it at `1` for 0.7.3.776. The MCP server's release version lives in `pyproject.toml`.
