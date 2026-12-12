# Scrap Mechanic Patch Manager

The desktop app can check, enable, and disable Slim Connect Tool, Scrap Mechanics MCP, Noclip, and Networking Fix independently. Patch source and assets are in the repository's `patches/` directory.

## Desktop app

Install the Python dependencies in your preferred environment with `python -m pip install -r requirements.txt`. On Linux, run `python install_shortcut.py` once using the same environment. Double-click **Scrap Mechanic Patch Manager.desktop** in this folder or launch **Scrap Mechanic Patch Manager** from your applications menu. If you move the repository or change Python environments, run the shortcut installer again. The app also starts with `python patch_manager_gui.py`.

Set **Game installation** to the folder containing `Release/ScrapMechanic.exe` and **User data** to the game profile folder named `User_<Steam ID>`. Changes are saved automatically in `${XDG_CONFIG_HOME:-~/.config}/scrap-mechanic-patch-manager/config.json` on Linux and `%APPDATA%/scrap-mechanic-patch-manager/config.json` on Windows. **Open config folder** opens the directory.

Close Scrap Mechanic before changing patches. Slim Connect Tool verifies the build and restores the stock executable when disabled. The **Scrap Mechanics MCP** toggle installs or removes the in-game **Scrap Mechanic MCP** mod. Re-enable it before opening a save that contains an **MCP Bridge**. See each project's README for its dependencies and how to activate the bridge in a world.

## Linux AppImage

Make `Scrap-Mechanic-Patch-Manager-x86_64.AppImage` executable and open it. It contains the GUI, patch installers, and the MCP stdio server. Use the same AppImage with `--cli` for patch commands, or configure your MCP client to run it with `--mcp --user-data "/path/to/User_<Steam ID>" serve`. Keep the file at that path while the client uses it.

The AppImage uses the desktop's XDG FileChooser portal for both folder pickers. Qt falls back to its own dialog if the portal is unavailable.

To build it, install a managed Python 3.12 with `uv python install 3.12`, build the Slim Connect Tool and Noclip runtime DLLs, then run `python build_appimage.py --appimagetool /path/to/appimagetool-x86_64.AppImage`. The download is available from the [appimagetool project](https://github.com/AppImage/appimagetool/releases). The default output is in `dist/`.

## Patch updates

Use **Versions…** on a patch to see the releases listed by its configured source. The picker marks the latest and current versions. Choose a row and click **Use version** to upgrade or downgrade directly. Close the game first. An enabled patch stays enabled and a disabled patch stays disabled. The selection persists until you change it or use **Update**. **Check updates** only checks for new releases.

The picker needs access to the source manifest. The manager verifies archive checksums before caching downloads. A source without a history lists only its latest release. The previous package remains available through **Roll back** even when the source is offline. Older managers can still use the same update URLs.

The equivalent commands in the AppImage are shown below. Substitute your actual game directory.

```sh
./Scrap-Mechanic-Patch-Manager-x86_64.AppImage --cli versions physics-performance
./Scrap-Mechanic-Patch-Manager-x86_64.AppImage --cli --game "/path/to/Scrap Mechanic" select physics-performance 0.4.0
```

Use **Check updates**, then **Update** on the patch you want. A failed application attempts to reapply the previous package. **Roll back** switches to the preceding cached or bundled version for the selected game installation or profile. The manager uses the bundled version as its fallback when upgrading an older installation it did not track. If an update is interrupted, run **Update** again to recover before retrying.

Open **Patch sources** to change a patch's manifest URL or add a patch. Sources are stored in `patch-sources.json` alongside the manager config. The default links point to the manifests in this repository. Packages are cached by version and SHA-256. A release version identifies immutable package bytes.

## Networking Fix

Close the game and toggle **Networking Fix** to reduce packet stalls when joining a host. The package version tracks the installer. The installer uses [Scrap-Mods Networking Fix 1.0.3](https://github.com/Scrap-Mods/networking-fix/releases/tag/v1.0.3) for game builds 0.7.3.776 and 0.7.4.778, with [SM-DLL-Injector 1.8](https://github.com/QuestionableM/SM-DLL-Injector/releases/tag/v1.8). The game's `-noinject` launch option suppresses module loading.

The installer recognizes a matching manual setup. **Disable** moves `Release/DLLModules/NetworkingFix.dll` into the game's `.networking-fix` cache. **Enable** restores it from there. Existing shared loaders and other modules stay in place.

On a clean installation, the first enable downloads missing DLLs from their upstream releases and verifies SHA-256 digests. It checks the stock runtime, saves a copy as `Release/vcruntime140_1_.dll`, and installs the loader as `Release/vcruntime140_1.dll`. Disabling the last module restores the original runtime if Patch Manager installed the loader. The installer stops if it encounters an unrecognized runtime or module.

In Patch Manager 1.0.0, select **Patch sources → Add a patch**, paste the following manifest URL, and download the package.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/networking-fix.json
```

## Gravity Tool

[Gravity Tool](../patches/gravity-tool/README.md) is a separate Creative mod available through **Patch sources**. It shares a Lua runtime with Noclip and MCP. Update Noclip to 1.1.0 or newer if you use either patch. You can enable the tool with flight disabled.

## Noclip

Enable **Noclip** before starting Scrap Mechanic. For multiplayer, the host and each guest who wants to fly need to apply the updated Noclip patch to their own installations. The host runs flight physics, and each player uses their own controls and settings menu. Noclip supports worlds that use the standard Creative or Survival player scripts.

Press **V** to toggle flight, or choose another **Toggle key** in the Noclip row of Patch Manager. Your movement bindings steer. **Jump** rises, **Crouch** (Ctrl) slows flight to 35% of base speed, and **Sprint** doubles the speed. Crouch takes priority when both are held. Look down and move forward to descend. Press **F7** in-game to adjust the base speed or click **Toggle key** and press a new letter or function key. Settings are saved per player in the world. If you set the toggle key to F7, the settings popup uses F8. The Patch Manager key is the default for worlds where you have not set a key in-game. If Q or Z still fail on an AZERTY keyboard, set **Movement keys** to **AZERTY** in the F7 menu.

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
