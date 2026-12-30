# Scrap Mechanic Patch Manager

The Linux x86-64 AppImage bundles Patch Manager, two local MCP servers and optional patch installers for Scrap Mechanic. Download the manager from [GitHub Releases](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases). The manager and patch sources live in this repository, with one directory per patch.

Starting with 1.4.0, the AppImage checks for stable manager releases at launch. Choose **Update and restart** to install a verified update at the same path and keep a backup. Older versions need a [one-time manual upgrade](Patch-Manager/README.md#updating-the-appimage).

Patch Manager 1.10.0 adds **Native Parallel**, **Dynamic** and fixed thread limits under [Physics → Solver](Patch-Manager/README.md#physics). It also shows available updates from the included catalog at startup. Close the game and update each patch separately. For a train test, try Bullet Experiments 0.13.0 with Dynamic, Physics Performance 0.12.0 under **Collisions** and Simple 6 in game. Use a copy of your world. Multiplayer validation is pending.

Patch Manager 1.5.0 includes [World Studio](patches/world-builder-mcp/STUDIO.md). Enable World Builder MCP and click **Open World Studio** to preview live edits, import tiles and export native worlds.

Use **Copy setup → Codex** or **Copy setup → Claude Code** in Patch Manager 1.4.0 or later to connect the in-game creation bridge, the World Builder tools, or both. Run each copied command in a terminal, then restart the client.

Patch Manager 1.3.0 and later automatically discover patches from the [official catalog](catalog.json). Use **Refresh** to discover additions or **Check updates** to also check versions. See [patch catalogs](Patch-Manager/README.md#patch-catalogs) to follow another publisher.

- [Patch Manager setup and updates](Patch-Manager/README.md)
- [Noclip controls](Patch-Manager/README.md#noclip)
- [Bullet Experiments solver profiles](patches/bullet-experiments/README.md)
- [Blueprint Refresh for live blueprints and local mods](patches/blueprint-refresh/README.md)
- [Lift Retention for procedural worlds](patches/lift-retention/README.md)
- [Unlimited Zoom for the player camera](patches/unlimited-zoom/README.md)
- [Lift Performance for large creations](patches/lift-performance/README.md)
- [Gravity Tool for Creative mode](patches/gravity-tool/README.md)
- [Larger Block Selection](patches/larger-block-selection/README.md)
- [Networking Fix for multiplayer clients](Patch-Manager/README.md#networking-fix)
- [Experimental Multiplayer Sync and ping meter](patches/multiplayer-sync/README.md)
- [Experimental Physics Performance and benchmark](patches/physics-performance/README.md)
- [Experimental Renderer Performance and visibility tests](patches/renderer-performance/README.md)
- [Scrap Mechanics MCP setup](patches/scrap-mechanics-mcp/README.md)
- [World Builder MCP and Tile Editor tools](patches/world-builder-mcp/README.md)
- [Quiet Error Popups](patches/quiet-local-maps/README.md)
- [Slim Connect Tool](patches/slim-connect-tool/README.md)
- [Water Performance preview](patches/water-performance/README.md)

## Publishing a patch

Build the native DLL for the patch if it uses one. Run `python Patch-Manager/build_patch_releases.py --patch noclip --version 1.0.1` from the repository root. Upload the generated ZIP to the matching tag, such as `noclip-v1.0.1`. Once the asset is available, copy the generated JSON to `updates/noclip.json` and run `python Patch-Manager/build_patch_releases.py --catalog`. Commit the manifest and any changes to `catalog.json` together. The catalog lists every published manifest in `updates/`, including optional patches. Each patch has its own manifest and the other patch links remain usable when one patch is released.

The release builder carries earlier published versions forward from `updates/<patch>.json` in a flat `history` array. Each older release supplies `version`, `archive`, `sha256` and optionally `entry_point`. The patch ID and installation paths stay the same. Keep the older release assets available. Publish a new version whenever package contents change. A source can omit history if only the latest release should appear in the version picker.

A patch manifest uses schema 1, a lowercase patch ID, a three-part numeric version, a name, a description, an archive URL, a SHA-256 digest, a Python entry point inside the ZIP, and a list of required paths chosen from `game` and `user_data`. Third-party entry points receive `--game` and/or `--user-data` followed by `status`, `enable`, or `disable`. They print a JSON object with an `enabled` boolean and use a nonzero exit status on failure. Enabling must be safe to repeat and must preserve the files needed to disable the patch. The built-in patches retain their existing installer interfaces.

Only add sources you trust to install software. The manifest digest verifies the downloaded bytes against the configured publisher. Public HTTPS sources work without a GitHub account. Private GitHub sources use `github://OWNER/REPOSITORY/REF/updates/PATCH-ID.json` and require repository access through GitHub CLI.
