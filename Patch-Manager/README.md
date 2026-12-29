# Scrap Mechanic Patch Manager

The desktop app lists published patches and lets you download, update, enable and disable them independently. Patch source and assets are in the repository's `patches/` directory.

## Desktop app

Install the Python dependencies in your preferred environment with `python -m pip install -r requirements.txt`. On Linux, run `python install_shortcut.py` once using the same environment. Double-click **Scrap Mechanic Patch Manager.desktop** in this folder or launch **Scrap Mechanic Patch Manager** from your applications menu. If you move the repository or change Python environments, run the shortcut installer again. The app also starts with `python patch_manager_gui.py`.

Open **Folders** to edit the paths. Set **Game installation** to the folder containing `Release/ScrapMechanic.exe` and **User data** to the game profile folder named `User_<Steam ID>`. Changes are saved automatically in `${XDG_CONFIG_HOME:-~/.config}/scrap-mechanic-patch-manager/config.json` on Linux and `%APPDATA%/scrap-mechanic-patch-manager/config.json` on Windows. The **More options** menu includes **Open config folder**, **Refresh** and **Patch sources**.

Press **Ctrl+F** to search names, descriptions and patch IDs. Combine the search with the status filter to narrow the list. Use **Download** if needed, then check **Enabled** to apply a patch or clear it to disable the patch.

Close Scrap Mechanic before changing patches. Slim Connect Tool verifies the build and restores the stock executable when disabled. The **Scrap Mechanics MCP** toggle installs or removes the in-game **Scrap Mechanic MCP** mod. Re-enable it before opening a save that contains an **MCP Bridge**. See each project's README for its dependencies and how to activate the bridge in a world.

## Physics

Close Scrap Mechanic and open **Physics**. Each of the four tabs has its own version, update button and enable switch. When a newer version is already listed locally, the update button appears on startup. Use **Check updates** to check online sources. You can switch back without downgrading the manager. Check the profile after a downgrade, as earlier versions support fewer profiles.

For local testing, the desktop shortcut runs this checkout. Place the same private manifests and SHA-256 named ZIPs used by `build_appimage.py --previews` in the repository's ignored `previews/` directory to use them in the desktop app too. Each preview replaces the matching official version list until you remove its manifest. Custom sources are unchanged. Public AppImage builds only include previews when explicitly requested.

- **Solver** controls [Bullet Experiments](../patches/bullet-experiments/README.md). With 0.13.0, try **Dynamic** on Simple 6 for trains. **Native Parallel** retains all solver rows. Use **Parallel 4/6/8** for fixed per-group ceilings. Choose Simple 1–8 in game. **Parallel** remains the default for new installations. Smart and Advanced use the game solver.
- **Collisions** controls [Physics Performance](../patches/physics-performance/README.md) including group scheduling and faster sensor scans in 0.12.0. Choose 0.11.0 to compare sensor behavior with the earlier traversal.
- **Water** controls [Water Performance](../patches/water-performance/README.md).
- **Lift** controls [Lift Performance](../patches/lift-performance/README.md) for placement and hologram checks. It requires the original Lift.lua.

These experiments target game build 0.7.3.776 with SM-DLL-Injector 1.8. Networking Fix includes the loader. Restart the game after making changes. Use a disposable save for tests. Multiplayer remains unverified. For a comparison, keep game settings, modules, versions and profiles identical on host and client and change one setting per run.

## Linux AppImage

Make `Scrap-Mechanic-Patch-Manager-x86_64.AppImage` executable and open it. It contains the GUI, patch installers, and both MCP stdio servers. Use the same AppImage with `--cli` for patch commands, or configure your MCP client to run it with `--mcp --user-data "/path/to/User_<Steam ID>" serve`. Keep the file at that path while the client uses it.

### Updating the AppImage

If you have 1.3.0 or earlier, download the [latest AppImage](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases/latest/download/Scrap-Mechanic-Patch-Manager-x86_64.AppImage) once. Close the manager, replace the old file at the same path and make the new file executable. Keep it in a writable folder on a filesystem that supports hard links. Your user account must own the file.

Starting with 1.4.0 the AppImage checks GitHub for a newer stable manager on launch and when you click **Check updates**. Click **Update and restart** to download it. The manager verifies the size and SHA-256 digest published by GitHub, runs the downloaded AppImage to check its version, and replaces the original at the same path. Settings, installed patches and MCP registrations stay in place. Restart running MCP clients to load the new servers.

The previous version stays beside the AppImage with a suffix such as `.previous-1.4.0`. If the new window fails to start within 30 seconds, the updater restores the old file. For a later manual rollback, close the manager and move the backup back to the original path. Remove old backups when you no longer need them.

Run the AppImage with `--cli manager-version` to print its version. Source checkouts use Git for manager updates.

### Connect Codex or Claude Code

In Patch Manager 1.4.0 or later, save your game and user data paths and enable the bridge you want. On its row choose **Copy setup → Codex** or **Copy setup → Claude Code**, paste the command into a terminal and run it. Repeat for the other bridge if needed, then restart the client. Claude Code registration uses user scope so the tools are available across projects. The commands use the saved paths at startup. Restart the client after changing profiles.

**Scrap Mechanics MCP** edits creations in a running game. Its command starts the AppImage with `--mcp serve`. Enable the world mod and attach a numbered bridge part as described in the [live bridge guide](../patches/scrap-mechanics-mcp/README.md).

**World Builder MCP (preview)** provides a separate tile and world editing server. Its command starts the AppImage with `--world-mcp`. **Open World Studio** in Patch Manager 1.5.0 opens a live 3D draft with Workshop models, import, clearance checks and native export. If you selected World Builder MCP 0.1.0 manually, update it to 0.2.0 first. **Open live plan…** still displays the 2D diagram of an exported MCP world. See the [setup and tool guide](../patches/world-builder-mcp/README.md).

### Desktop integration and packaging

The AppImage uses the desktop's XDG FileChooser portal for both folder pickers. Qt falls back to its own dialog if the portal is unavailable.

To build it, install a managed Python 3.12 with `uv python install 3.12`, build the Slim Connect Tool and Noclip runtime DLLs, then run `python build_appimage.py --appimagetool /path/to/appimagetool-x86_64.AppImage`. The download is available from the [appimagetool project](https://github.com/AppImage/appimagetool/releases). The default output is in `dist/`.

## Patch catalogs

Starting with **Patch Manager 1.3.0**, the [official catalog](https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/catalog.json) is included automatically. Replace the older AppImage once. Existing settings, individually added sources and selected versions stay in place.

- **Refresh** checks subscribed catalogs for new patches and reads local installation status. This also happens on launch. The bundled list and previously discovered entries remain available offline.
- **Check updates** also checks for newer versions of known patches. You choose when to download, update and enable a patch. Catalog discovery only reads JSON.
- **Patch sources → Add a patch or catalog** accepts an individual manifest or a whole catalog. Only subscribe to publishers you trust. You can still select a specific patch to override its manifest URL.
- **Patch sources → Manage catalogs** pauses or resumes discovery for one list. Pausing a list or removing an entry from it keeps known patches available for updates and removal.

A catalog contains manifest links. Relative links resolve from the catalog location. Absolute HTTPS links and private `github://` URLs also work. Each list can contain up to 256 links. Give each patch a stable, unique ID and keep its install paths unchanged.

```json
{
  "schema": 1,
  "patches": [
    "updates/gravity-tool.json",
    "updates/larger-block-selection.json"
  ]
}
```

Subscriptions and discovered metadata are stored in `patch-catalogs.json` beside the config file. Individual choices in `patch-sources.json` take priority. If a new link fails, Refresh retries it later.

For the AppImage CLI, use `--cli refresh` for discovery, `--cli add-source URL` to subscribe or resume, and `--cli pause-catalog URL` to pause. A full `--cli check` also runs discovery. The `status` command stays local.

## Patch updates

Click the current version or **Choose version…** on a patch to see the releases listed by its configured source. The picker marks the latest and current versions. Choose a row and click **Use version** to upgrade or downgrade directly. Close the game first. An enabled patch stays enabled and a disabled patch stays disabled. The selection persists until you change it or use **Update**. **Check updates** only checks for new releases.

The picker needs access to the source manifest. The manager verifies archive checksums before caching downloads. A source without a history lists only its latest release. The previous package remains available through **Roll back** even when the source is offline. Older managers can still use the same update URLs.

The equivalent commands in the AppImage are shown below. Substitute your actual game directory.

```sh
./Scrap-Mechanic-Patch-Manager-x86_64.AppImage --cli versions physics-performance
./Scrap-Mechanic-Patch-Manager-x86_64.AppImage --cli --game "/path/to/Scrap Mechanic" select physics-performance 0.4.0
```

Use **Check updates**, then **Update** on the patch you want. A failed application attempts to reapply the previous package. **Roll back** switches to the preceding cached or bundled version for the selected game installation or profile. The manager uses the bundled version as its fallback when upgrading an older installation it did not track. If an update is interrupted, click **Resume update** to recover before retrying.

Packages are cached by version and SHA-256. A release version identifies immutable package bytes.

## Networking Fix

Close the game and toggle **Networking Fix** to reduce packet stalls when joining a host. The package version tracks the installer. The installer uses [Scrap-Mods Networking Fix 1.0.3](https://github.com/Scrap-Mods/networking-fix/releases/tag/v1.0.3) for game builds 0.7.3.776 and 0.7.4.778, with [SM-DLL-Injector 1.8](https://github.com/QuestionableM/SM-DLL-Injector/releases/tag/v1.8). The game's `-noinject` launch option suppresses module loading.

The installer recognizes a matching manual setup. Clearing **Enabled** moves `Release/DLLModules/NetworkingFix.dll` into the game's `.networking-fix` cache. Checking **Enabled** restores it from there. Existing shared loaders and other modules stay in place.

On a clean installation, the first enable downloads missing DLLs from their upstream releases and verifies SHA-256 digests. It checks the stock runtime, saves a copy as `Release/vcruntime140_1_.dll`, and installs the loader as `Release/vcruntime140_1.dll`. Disabling the last module restores the original runtime if Patch Manager installed the loader. The installer stops if it encounters an unrecognized runtime or module.

In Patch Manager 1.0.0, select **Patch sources → Add a patch**, paste the following manifest URL, and download the package.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/networking-fix.json
```

## Gravity Tool

[Gravity Tool](../patches/gravity-tool/README.md) is a separate Creative mod in the official catalog. It shares a Lua runtime with Noclip and MCP. Update Noclip to 1.1.0 or newer if you use either patch. You can enable the tool with flight disabled.

## Noclip

To offer a locally built release in Patch Manager, run `python patch_manager.py --game "/path/to/Scrap Mechanic" stage noclip dist/staged/noclip.json` from this directory with the matching ZIP beside the manifest. Staging caches the package and leaves the game unchanged. The **Update** button installs the staged version. After installation, update checks use the configured source again.

Enable **Noclip** before starting Scrap Mechanic. For multiplayer, the host and each guest who wants to fly need to apply the updated Noclip patch to their own installations. The host runs flight physics, and each player uses their own controls and settings menu. Noclip supports worlds that use the standard Creative or Survival player scripts.

Press **V** to toggle flight, or choose another **Toggle key** in the Noclip row of Patch Manager. Your movement bindings steer. **Jump** rises, **Crouch** (Ctrl) slows flight to 35% of base speed, and holding **Sprint** switches to the sprint speed. Crouch takes priority when both are held. Look down and move forward to descend. Press **F7** in-game to adjust **Base speed** and **Sprint speed** independently from 2 to 500 m/s (defaults of 10 and 20 m/s), or click **Toggle key** and press a new letter or function key. If you set the toggle key to F7, the settings popup uses F8. If Q or Z still fail on an AZERTY keyboard, set **Movement keys** to **AZERTY** in the F7 menu.

Both speeds, the toggle key and the keyboard layout are shared across worlds on this game installation. Noclip imports your settings from the first world you open after upgrading and stores them in `Data/ScrapNoclip/binding.json`. Later changes in F7 or the Patch Manager use this local file. Joining another host keeps your own settings. Flight starts off in each world.

Flight moves the player through the character controller, so the game handles FOV, camera modes, and building aim. The patch targets Scrap Mechanic 0.7.3.776 and installs independently of Slim Connect Tool. If the built runtime is missing, use an x86-64 MinGW-w64 toolchain and run `python ../patches/noclip/runtime/build.py "/path/to/Scrap Mechanic/Release/lua51.dll"` against the stock DLL before enabling the patch.

## Command line

```sh
python patch_manager.py --game "/path/to/Scrap Mechanic" --user-data "/path/to/User_<Steam ID>" status
python patch_manager.py --game "/path/to/Scrap Mechanic" enable slim-connect-tool
python patch_manager.py --game "/path/to/Scrap Mechanic" disable slim-connect-tool
python patch_manager.py --game "/path/to/Scrap Mechanic" enable networking-fix
python patch_manager.py --game "/path/to/Scrap Mechanic" disable networking-fix
python patch_manager.py --game "/path/to/Scrap Mechanic" enable noclip
python patch_manager.py --game "/path/to/Scrap Mechanic" disable noclip
python patch_manager.py --game "/path/to/Scrap Mechanic" bind noclip F6
python patch_manager.py --game "/path/to/Scrap Mechanic" --user-data "/path/to/User_<Steam ID>" enable scrap-mechanics-mcp
python patch_manager.py --game "/path/to/Scrap Mechanic" --user-data "/path/to/User_<Steam ID>" disable scrap-mechanics-mcp
```

`status` accepts an optional patch name. Results are keyed by patch ID and include `enabled` on success or `error` on failure. A failing operation exits with status 1.
