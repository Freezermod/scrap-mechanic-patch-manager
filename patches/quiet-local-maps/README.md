# Quiet Error Popups

Formerly **Quiet Local Maps**. Close Scrap Mechanic, enable the patch and choose a filter in the **Hide** menu. The selection applies on the next launch of 0.7.3.776 with SM-DLL-Injector 1.8 (included in Networking Fix).

- **Unpublished tiles and worlds** keeps the original default. It skips Workshop publication notices for local tiles and worlds when creating a map.
- **All error popups** also dismisses single-button game errors and warnings, including missing dependencies, load failures and connection errors. The patch recognizes the game's error identifiers and localized `ERRMSG_` strings. It runs the normal OK action. Dialogs requiring a decision, system dialogs, HUD alerts and custom messages without a recognized error identifier stay visible.

Switch back to the first option to diagnose a failed load or connection. Disabling the patch removes the saved filter. The patch leaves game files, saves, dependency checks and Workshop publication status unchanged.

The original package ID and DLL name are retained for upgrades. The CLI equivalent of selecting the second option is `python Patch-Manager/patch_manager.py --game "/path/to/Scrap Mechanic" mode quiet-local-maps all`. Use `tiles` for the default.

## Build

From the repository root, build the module before building the AppImage.

```sh
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -static -s \
  -Wl,--no-insert-timestamp patches/quiet-local-maps/runtime/quiet_maps.c \
  -o patches/quiet-local-maps/runtime/QuietLocalMaps.dll
```
