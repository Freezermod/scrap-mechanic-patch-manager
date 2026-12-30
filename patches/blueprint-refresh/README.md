# Blueprint Refresh

Enable **Blueprint Refresh** in Patch Manager with Scrap Mechanic closed. This patch requires build 0.7.3.776 and SM-DLL-Injector 1.8, included with Networking Fix. Disable the patch from the same manager with the game closed.

Open **Load Creation** on an empty lift. Copy a new creation folder into the active user's `Blueprints` directory. The folder should contain a valid `description.json` with type `Blueprint` and a unique UUID in `localId`, plus `blueprint.json` and the usual thumbnail. The list updates within about a second. The existing search still applies.

The patch scans while the lift browser is visible. Additions made while it is closed are picked up when it opens. It skips IDs already loaded by the game. Restart the game to pick up external deletions or replacements of a loaded ID. Use complete creations from trusted sources. JSON syntax checks cannot validate game content.

## Implementation and testing

The DLL wraps the lift GUI update through its vtable. A worker checks directory entries and parses new files. On the game thread the patch checks the UGC registry under its shared lock, calls the game's single-folder importer and refreshes the current search. The installer checks file offsets and the runtime verifies corresponding code in memory before replacing the vtable slot. The executable on disk stays unchanged.

Build with MinGW-w64 GCC and nlohmann/json headers installed. Run these commands from this directory. Set `JSON_INCLUDE` to the directory containing `nlohmann/` if needed.

```sh
./runtime/build.sh
tmp=$(mktemp -d)
g++ -std=c++17 -Wall -Wextra -Werror test_scan.cpp -o "$tmp/test_scan"
"$tmp/test_scan" "$tmp"
```

Restart Patch Manager after building the DLL. To package the local release, run `python Patch-Manager/build_patch_releases.py --patch blueprint-refresh --version 0.1.0` from the repository root.

For an in-game regression test, start a Creative world with a test creation absent. Search for its name on an empty lift, then restore the folder while the search is visible. Check that the preview appears and **Build** places the creation. A partial JSON file should remain absent until the copy finishes. Two folders with the same ID should produce one result.
