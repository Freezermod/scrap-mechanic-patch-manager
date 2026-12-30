# Blueprint Refresh

Enable **Blueprint Refresh** in Patch Manager with Scrap Mechanic closed. This patch requires build 0.7.3.776 and SM-DLL-Injector 1.8, included with Networking Fix. Disable the patch from the same manager with the game closed.

Copy complete content folders into the active user's profile. Each folder needs a valid `description.json` with a unique UUID in `localId`. Keep the original content files and previews together.

| Folder | Type | When it appears |
| --- | --- | --- |
| `Blueprints` or `Mods` | Blueprint | During play, even with the lift browser open. The current search still applies. |
| `Mods` | Blocks and Parts, Custom Game, World | In the corresponding menus, including an open creation screen. Return to the main menu if already playing. |
| `Mods` | Tile, Terrain Assets, Challenge Pack, Challenge Level | Registered in the game's content library at the menu. Separate editor processes are outside the patch's scope. |

Allow about a second for a blueprint and two seconds for other content. Enable any desired mods when starting a world. Active worlds keep their current mods. Only immediate subfolders are scanned, so blueprints embedded as internal assets of a custom game stay private to it.

The patch handles additions. Restart the game for external deletions and replacements of loaded IDs. For large downloads, finish copying outside the watched folders and move the complete folder into place. The scanner checks basic files and metadata but cannot verify that all assets or dependencies are present. Only install trusted mods.

## Implementation and testing

The DLL wraps the menu and play state updates through their vtables. A worker scans the local folders. The game thread checks for duplicate IDs and calls the same folder importer used by SteamWorkshopManager (RVA `0x614dd0`). The game's regular update dispatches the queued notifications to the menus (RVA `0x619cb0`). No Steam subscriptions or downloads are changed. The installer and runtime check the supported game routines. The executable on disk stays unchanged.

Build with MinGW-w64 GCC and nlohmann/json headers installed. Run these commands from this directory. Set `JSON_INCLUDE` to the directory containing `nlohmann/` if needed.

```sh
./runtime/build.sh
tmp=$(mktemp -d)
g++ -std=c++17 -Wall -Wextra -Werror test_scan.cpp -o "$tmp/test_scan"
"$tmp/test_scan" "$tmp"
```

Restart Patch Manager after building the DLL. To package the local release, run `python Patch-Manager/build_patch_releases.py --patch blueprint-refresh --version 0.2.0` from the repository root.

For an in-game regression test, start a Creative world with a test creation absent. Search for its name on an empty lift, then restore the folder while the search is visible. Check that the preview appears and **Build** places the creation. A partial JSON file should remain absent until the copy finishes. Two folders with the same ID should produce one result.


To test menu updates, open Creative world creation and add a world and a parts mod to `Mods`. Check both lists and start a world with the new mod enabled. Add a custom game during play and check its listing after returning to the main menu.

Version 0.2.0 was tested on Linux with Proton. Six content types were verified in the game registry with a fresh test cache. Challenge packs and levels were covered by scanner tests only. Multiplayer remains untested.
